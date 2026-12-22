<!--
  ArbiterV2JudgeReport

  One panel judge's verdicts from top to bottom: what it reviewed, how often
  each model gives its rating, its verdicts per dimension, its confidence, and
  the articles. The sampling frame goes above the percentages, because every
  share below is conditional on the panel having already disagreed.

  Used for the published arbiter and for a second judge. Their frames are not
  the same: the second one selects over the whole generation and was shown no
  reversal on some of its articles, so its frame is described from what its
  file records (`metadata.selection`), never from the published run's wording.
-->
<script lang="ts">
	import { num } from '#lib/i18n/utils.js';
	import { t } from '#lib/i18n/index.js';
	import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
	import { publishedJudge, type PanelJudge } from '#lib/stores/index.js';
	import { datasetState } from '#lib/stores/datasets.svelte.js';
	import type { DatasetId } from '#lib/types/data.js';
	import { getConfidenceLabel } from '#lib/utils/arbiter.js';
	import { fillTemplate } from '#lib/utils/fillTemplate.js';
	import { dissentOutcomes } from '#lib/utils/judgeComparison.js';
	import ShareBar, { type ShareSegment } from '#lib/components/common/ShareBar.svelte';
	import ChartCard from '#lib/components/ui/ChartCard.svelte';
	import ArbiterCoverage from './ArbiterCoverage.svelte';
	import ArbiterV2DimensionVerdicts from './ArbiterV2DimensionVerdicts.svelte';
	import ArbiterV2StatsCards from './ArbiterV2StatsCards.svelte';
	import ArbiterV2ArticleTable from './ArbiterV2ArticleTable.svelte';
	import JudgeDissentOutcomes from './JudgeDissentOutcomes.svelte';
	import TableIcon from '@lucide/svelte/icons/table';

	interface ArbiterV2JudgeReportProps {
		/** A judge whose file has loaded. */
		judge: PanelJudge;
		/** Articles in the corpus; 0 while loading. */
		corpusTotal: number;
		onSelect: (articleId: string) => void;
	}

	let { judge, corpusTotal, onSelect }: ArbiterV2JudgeReportProps = $props();

	const second = $derived(judge.id === 'second');
	const stats = $derived(judge.statistics);
	const selection = $derived(judge.data?.metadata.selection);

	const nameOf = (id: DatasetId) => datasetState.getById(id)?.name ?? id;
	const namesOf = (ids: readonly DatasetId[]) => ids.map(nameOf).join(', ');

	/**
	 * The conditionality note names the rule the run selected on, read from the
	 * file rather than assumed: a future run under a different rule must not
	 * ship a sentence describing this one. Files from before the rule was
	 * recorded selected on spread alone.
	 */
	const frameNote = $derived.by(() => {
		if (second) {
			return fillTemplate(
				selection?.frame === 'recused' ? $t.judges.frameRecused : $t.judges.frameFull,
				{
					judged: $num(stats.totalEvaluated),
					frame: $num(selection?.frame_articles ?? 0),
					shared: $num(selection?.frame_in_published_arbiter ?? 0),
					only: $num(selection?.recused_only_articles ?? 0),
					negative: $num(selection?.recused_only_sole_negative ?? 0),
					positive: $num(selection?.recused_only_sole_positive ?? 0),
					model: namesOf(publishedJudge.recusedIds)
				}
			);
		}
		switch (selection?.arbiter_rule ?? 'spread') {
			case 'valence':
				return $t.arbiterV2.samplingFrameNote;
			case 'spread-or-valence':
				return $t.arbiterV2.samplingFrameNoteUnion;
			default:
				return $t.arbiterV2.samplingFrameNoteSpread;
		}
	});

	/** What else a reader of the second judge's frame has to know. */
	const frameNotes = $derived.by(() => {
		if (!second || !selection) return [];
		const notes: string[] = [];
		if (selection.limit != null)
			notes.push(
				fillTemplate($t.judges.frameLimited, { count: $num(selection.selected_articles) })
			);
		if (selection.panel_flip_hidden)
			notes.push(
				fillTemplate($t.judges.frameHidden, {
					hidden: $num(selection.panel_flip_hidden),
					recused: namesOf(judge.recusedIds)
				})
			);
		notes.push($t.judges.frameCoverage);
		return notes;
	});

	/** Over the generation: the panel whose reversals selected the articles. */
	const outcomes = $derived(second ? dissentOutcomes(judge.rows, datasetIdsOf('v2')) : null);

	const confidenceSegments = $derived<ShareSegment[]>([
		{
			key: 'high',
			label: getConfidenceLabel('high', $t),
			count: stats.confidence.high,
			color: 'var(--sentiment-arbiter)'
		},
		{
			key: 'medium',
			label: getConfidenceLabel('medium', $t),
			count: stats.confidence.medium,
			color: 'var(--sentiment-arbiter-light)'
		},
		{
			key: 'low',
			label: getConfidenceLabel('low', $t),
			count: stats.confidence.low,
			pattern: 'hatch'
		}
	]);
</script>

<!-- Sampling frame first: the shares below are conditional on it. -->
<div class="mb-6">
	<ArbiterCoverage evaluated={stats.totalEvaluated} {corpusTotal} note={frameNote} />
	{#if frameNotes.length > 0}
		<ul class="frame-notes">
			{#each frameNotes as note (note)}<li>{note}</li>{/each}
		</ul>
	{/if}
</div>

{#if outcomes && outcomes.length > 0}
	<div class="mb-6">
		<ChartCard variant="arbiter">
			<JudgeDissentOutcomes
				{outcomes}
				focusIds={publishedJudge.recusedIds}
				withheldIds={judge.recusedIds}
			/>
		</ChartCard>
	</div>
{/if}

<div class="mb-6">
	<ArbiterV2StatsCards {stats} rows={judge.rows} data={judge.data} {corpusTotal} {second} />
</div>

<div class="panels mb-6">
	<ChartCard variant="arbiter">
		<h2 class="panel-title">{$t.arbiterV2.byDimension}</h2>
		<ArbiterV2DimensionVerdicts {stats} />
	</ChartCard>

	<ChartCard variant="arbiter">
		<h2 class="panel-title">{$t.arbiterV2.confidenceDistribution}</h2>
		<ShareBar
			segments={confidenceSegments}
			total={stats.totalEvaluated}
			label={$t.arbiterV2.confidenceDistribution}
		/>
	</ChartCard>
</div>

<section class="evaluated-articles-section mt-8">
	<div class="section-header mb-4">
		<div class="section-eyebrow">
			<TableIcon size={12} strokeWidth={2.25} aria-hidden="true" />
			<span>{$t.arbiterV2.evaluatedArticles}</span>
		</div>
		<p class="section-lede">{$t.arbiterV2.evaluatedArticlesSubtitle}</p>
	</div>

	<ArbiterV2ArticleTable
		rows={judge.rows}
		legend={judge.legend}
		exportName={second ? judge.data?.metadata.arbiter_model : undefined}
		onSelect={(row) => onSelect(row.articleId)}
	/>
</section>

<style>
	/* Stacked: side by side, the short confidence bar was stretched to the
	   height of the verdict table and left mostly empty. */
	.panels {
		display: grid;
		gap: var(--space-6);
	}

	.panel-title {
		font-family: var(--font-display);
		font-size: var(--font-size-lg);
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
		margin: 0 0 var(--space-4);
	}

	.evaluated-articles-section {
		border-top: 1px solid var(--border-subtle);
		padding-top: var(--space-8);
	}

	.section-header {
		padding-bottom: var(--space-4);
	}

	.section-eyebrow {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--sentiment-arbiter-light);
		margin-bottom: var(--space-2);
	}

	.section-lede {
		font-family: var(--font-sans);
		font-size: var(--font-size-sm);
		line-height: 1.5;
		color: var(--text-muted);
		max-width: var(--prose-width);
		margin: 0;
	}

	.frame-notes {
		margin: var(--space-3) 0 0;
		padding-left: var(--space-5);
		list-style: disc;
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-secondary);
		max-width: var(--prose-width);
	}

	.frame-notes li + li {
		margin-top: var(--space-1-5);
	}
</style>
