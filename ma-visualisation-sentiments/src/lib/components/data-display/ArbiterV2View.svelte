<!--
  ArbiterV2View — the generation-2 panel arbiters

  One judge (Claude Opus 5) sees every anonymised analysis of an article at once
  and returns a single set of verdicts, so there is no model pair to pick here
  and no `model_a_is_first` to unwind.

  A second judge from another developer can publish beside it. When its file is
  there, a switch offers its own report and a comparison of the two; without
  it the switch stays out of the way and the view is the published judge's
  alone. A link that asks for the second judge (`panelJudge`) always gets an
  answer, including "not published".

  The article lists are joined to the corpus, so a verdict can be read against
  the article it judges. The arbiter files carry ids only, so the page loads
  every panel model's scores, independently of the pairwise comparison mode.
-->
<script lang="ts">
	import DetailLinkNotice from '#lib/components/common/DetailLinkNotice.svelte';
	import { arbiterSelectionState, viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import {
		articleState,
		datasetState,
		publishedJudge,
		secondJudge,
		type PanelJudge
	} from '#lib/stores/index.js';
	import { t } from '#lib/i18n/index.js';
	import ChartCard from '#lib/components/ui/ChartCard.svelte';
	import Spinner from '#lib/components/common/Spinner.svelte';
	import EmptyState from '#lib/components/common/EmptyState.svelte';
	import ResourceLoadError from '#lib/components/common/ResourceLoadError.svelte';
	import ArbiterV2ArticleDetailModal from '#lib/components/common/ArbiterV2ArticleDetailModal.svelte';
	import ChartTypeToggle from '#lib/components/viz/ChartTypeToggle.svelte';
	import ArbiterV2JudgeReport from './ArbiterV2JudgeReport.svelte';
	import JudgeComparison from './JudgeComparison.svelte';
	import GavelIcon from '@lucide/svelte/icons/gavel';

	type Mode = 'published' | 'second' | 'compare';

	/**
	 * Corpus denominator. The arbiter metadata's `total_articles` counts what the
	 * arbiter was *given*, so the corpus size comes from the loaded datasets, as
	 * in the v1 view. Every model ships one row per article, so the smallest
	 * loaded set is simply the corpus.
	 *
	 * This counts rows, not annotations, and the two have come apart: Qwen3.8
	 * 27B carries 200 rows whose scores are null, permanently. That is right
	 * here — the frame being described is "of the whole corpus, this many were
	 * arbitrated" — but it means this number must not be reused as a per-model
	 * coverage denominator.
	 */
	const corpusTotal = $derived.by(() => {
		const sizes = datasetState.availableInGeneration
			.map((dataset) => articleState.datasets[dataset.id]?.length ?? 0)
			.filter((size) => size > 0);
		return sizes.length > 0 ? Math.min(...sizes) : 0;
	});

	const mode = $derived<Mode>(viewOptionsState.panelJudge);
	const publishedName = $derived($t.arbiterV2.modelName);
	const secondName = $derived(secondJudge.name ?? $t.judges.second);

	/** Offered once there is something to switch to, or when a link asked for it. */
	const showSwitch = $derived(
		mode !== 'published' ||
			secondJudge.state.status === 'ready' ||
			secondJudge.state.status === 'error'
	);

	/** The judges the current mode reads; all of them must be ready to render it. */
	const judges = $derived<PanelJudge[]>(
		mode === 'compare'
			? [publishedJudge, secondJudge]
			: [mode === 'second' ? secondJudge : publishedJudge]
	);
	const failed = $derived(judges.find((judge) => judge.state.status === 'error'));
	const missing = $derived(
		judges.find(
			(judge) =>
				judge.state.status === 'absent' ||
				(judge.state.status === 'ready' && !judge.statistics.hasData)
		)
	);
	const ready = $derived(judges.every((judge) => judge.statistics.hasData));

	const heading = $derived.by(() => {
		switch (mode) {
			case 'second':
				return {
					eyebrow: secondJudge.statistics.arbiterModel || $t.judges.second,
					title: $t.judges.secondTitle,
					lede: $t.judges.secondSubtitle
				};
			case 'compare':
				return {
					eyebrow: `${publishedName} · ${secondName}`,
					title: $t.judges.compareTitle,
					lede: $t.judges.compareSubtitle
				};
			default:
				return {
					eyebrow: publishedJudge.statistics.arbiterModel || publishedName,
					title: $t.arbiterV2.viewTitle,
					lede: $t.arbiterV2.viewSubtitle
				};
		}
	});

	function selectJudge(value: string) {
		viewOptionsState.panelJudge = value as Mode;
		// Another judge is another list: its page 7 is not this one's.
		viewOptionsState.panelPage = 1;
	}

	/**
	 * The verdicts behind the open article: this mode's, or the other judge's
	 * when only that one read it, so a link never dead-ends on the switch.
	 */
	const opened = $derived.by(() => {
		const id = arbiterSelectionState.articleId;
		if (!id) return [];
		const find = (list: PanelJudge[]) =>
			list.flatMap((judge) => {
				const row = judge.rows.find((candidate) => candidate.articleId === id);
				return row ? [{ judge, row }] : [];
			});
		const own = find(judges);
		return own.length > 0 ? own : find([publishedJudge, secondJudge]);
	});

	const closeDetail = () => (arbiterSelectionState.articleId = null);
	const openDetail = (articleId: string) => (arbiterSelectionState.articleId = articleId);
</script>

{#if ready && arbiterSelectionState.articleId && opened.length === 0 && secondJudge.state.status !== 'loading'}
	<DetailLinkNotice onClose={closeDetail} />
{/if}

<div class="arbiter-view">
	<header class="arbiter-header mb-6">
		<div class="arbiter-eyebrow">
			<GavelIcon size={12} strokeWidth={2.25} aria-hidden="true" />
			<span>{heading.eyebrow}</span>
		</div>
		<h1 class="arbiter-title">{heading.title}</h1>
		<p class="arbiter-lede">{heading.lede}</p>
		{#if showSwitch}
			<div class="judge-switch">
				<ChartTypeToggle
					options={[
						{ value: 'published', label: publishedName },
						{ value: 'second', label: secondName },
						{ value: 'compare', label: $t.judges.compare }
					]}
					value={mode}
					onChange={selectJudge}
					ariaLabel={$t.judges.label}
				/>
			</div>
		{/if}
	</header>

	<!-- Loading is the page's: `dataRequirements` asks for both arbiter files and
	     the whole panel's scores whenever this view is on screen. -->
	{#if failed?.state.status === 'error'}
		<ResourceLoadError error={failed.state.error} onRetry={() => failed.retry(fetch)} />
	{:else if missing}
		<EmptyState
			title={missing.id === 'second' ? $t.judges.absentTitle : $t.arbiterV2.noData}
			lede={missing.id === 'second' ? $t.judges.absentLede : $t.arbiterV2.noDataDescription}
		/>
	{:else if !ready}
		<ChartCard>
			<div class="flex flex-col items-center justify-center py-16">
				<Spinner
					size="2xl"
					--spinner-track="var(--border-default)"
					--spinner-accent="var(--sentiment-arbiter)"
				/>
				<p class="loading-note">
					{mode === 'published' ? $t.arbiterV2.loading : $t.judges.loading}
				</p>
			</div>
		</ChartCard>
	{:else if mode === 'compare'}
		<JudgeComparison onSelect={openDetail} />
	{:else}
		{#key mode}
			<ArbiterV2JudgeReport judge={judges[0]} {corpusTotal} onSelect={openDetail} />
		{/key}
	{/if}
</div>

<ArbiterV2ArticleDetailModal verdicts={opened} onClose={closeDetail} />

<style>
	.arbiter-view {
		width: 100%;
	}

	.arbiter-header {
		border-bottom: 1px solid var(--border-subtle);
		padding-bottom: var(--space-6);
	}

	.arbiter-eyebrow {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--sentiment-arbiter-light);
		margin-bottom: var(--space-3);
	}

	.arbiter-title {
		font-family: var(--font-display);
		/* 26 → 34px, between two steps of the type scale. */
		font-size: clamp(var(--font-size-2xl), calc(var(--font-size-xl) + 1.5vw), var(--font-size-3xl));
		font-weight: 600;
		line-height: 1.05;
		color: var(--text-primary);
		margin: 0 0 var(--space-3);
		letter-spacing: var(--tracking-snug);
	}

	.arbiter-lede {
		font-family: var(--font-sans);
		font-size: var(--font-size-base);
		line-height: 1.6;
		color: var(--text-secondary);
		max-width: var(--prose-width);
		margin: 0;
	}

	.loading-note {
		color: var(--text-secondary);
	}

	.judge-switch {
		margin-top: var(--space-5);
	}
</style>
