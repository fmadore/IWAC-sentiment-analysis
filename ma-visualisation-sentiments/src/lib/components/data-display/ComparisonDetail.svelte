<!--
  ComparisonDetail Component
  
  Displays detailed comparison between ChatGPT and Gemini analysis for an article.
  Shows article metadata, discrepancy summary, dimension comparisons, and arbiter verdict.
  
  Features:
  - Article metadata display (journal, date, link)
  - Overall discrepancy summary with per-dimension breakdown
  - Side-by-side comparison panels for each dimension
  - Arbiter section for AI judge verdict
  
  Refactored to use:
  - ComparisonPanel for dimension comparisons
  - ArbiterSection for arbiter verdict
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import EmptyState from '#lib/components/common/EmptyState.svelte';
	import type { ComparisonData, DiscrepancyDimension } from '#lib/types/data.js';
	import type { Translations } from '#lib/i18n/types.js';
	import ComparisonPanel from '#lib/components/common/ComparisonPanel.svelte';
	import ArbiterSection from '#lib/components/common/ArbiterSection.svelte';
	import ArbiterV2VerdictPanel from '#lib/components/common/ArbiterV2VerdictPanel.svelte';
	import { generationOf } from '#lib/domain/sentimentContract.js';
	import { getJournalName } from '#lib/utils/format.js';
	import { getArticleUrl, getModelDisplayName } from '#lib/utils/format.js';
	import IIIFViewer from '#lib/components/viz/IIIFViewer.svelte';
	import { discrepancyAttributes } from '#lib/utils/discrepancy.js';
	import { t } from '#lib/i18n/index.js';
	import { fmtDate } from '#lib/i18n/utils.js';
	import { selectionDiff } from '#lib/stores/derivations.js';
	import {
		comparisonState,
		datasetState,
		getArbiterForArticle,
		getArbiterV2RowForArticle,
		loadArbiterV2Panel,
		loadJustifications,
		justificationsOf
	} from '#lib/stores/index.js';

	// Props: Accept comparison data as a prop
	let { comparison }: { comparison: ComparisonData | null } = $props();

	/** Read statically, so the i18n key check sees every label. */
	const DIMENSION_LABEL: Record<DiscrepancyDimension, (labels: Translations) => string> = {
		polarity: (labels) => labels.comparison.polarity,
		subjectivity: (labels) => labels.comparison.subjectivity,
		centrality: (labels) => labels.comparison.centrality
	};

	/**
	 * The gaps shown are always the measured ones, however the row was reached.
	 * Under a one- or two-dimension filter, the total the table sorts and
	 * filters on is named beneath them.
	 */
	const selectionNote = $derived.by(() => {
		const subset = comparisonState.dimensionSubset;
		if (!comparison || !subset) return null;
		const names = subset.map((dimension) => DIMENSION_LABEL[dimension]($t)).join(' + ');
		const total = selectionDiff(comparison.discrepancies, subset);
		return `${$t.comparison.selectionDiscrepancyValue.replace('{count}', String(total))} (${names})`;
	});

	// Both models' justification prose loads on demand (see articles.svelte.ts);
	// a comparison detail needs each side's reasoning, not just the scores.
	// Untracked, so this effect follows the comparison, not every load state.
	$effect(() => {
		if (comparison) {
			const { modelAId, modelBId } = comparison;
			const articleIds = [comparison.article['o:id']];
			untrack(() => {
				loadJustifications(modelAId, fetch, articleIds).catch((error) =>
					console.error('Failed to load model A justification:', error)
				);
				loadJustifications(modelBId, fetch, articleIds).catch((error) =>
					console.error('Failed to load model B justification:', error)
				);
			});
		}
	});

	// Prose is merged in place into raw state; this re-reads it when it lands.
	const proseA = $derived(justificationsOf(comparison?.modelA));
	const proseB = $derived(justificationsOf(comparison?.modelB));

	// Check if arbiter data exists for this article
	const hasArbiterData = $derived(
		comparison ? getArbiterForArticle(comparison.article['o:id']) !== null : false
	);

	/**
	 * A generation-2 pair has no pairwise arbiter; its verdict, when there is
	 * one, is the panel's, and covers all five analyses rather than the two on
	 * screen. The panel component says so in its note. The other three
	 * models' ratings arrive in the background — comparison mode loads only
	 * the pair — and the chips read "loading" until they do.
	 */
	const panelRow = $derived(
		comparison && generationOf(comparison.modelAId) === 'v2'
			? getArbiterV2RowForArticle(comparison.article['o:id'])
			: null
	);

	// Untracked: the loader reads every dataset's load state synchronously, and
	// this effect must re-run for a new verdict row, not for each of those.
	$effect(() => {
		if (panelRow) {
			untrack(() => loadArbiterV2Panel(fetch)).catch((error) =>
				console.error('Failed to load the panel datasets for the verdict:', error)
			);
		}
	});

	const modelAName = $derived(
		comparison ? getModelDisplayName(comparison.modelAId, datasetState.available) : 'Model A'
	);
	const modelBName = $derived(
		comparison ? getModelDisplayName(comparison.modelBId, datasetState.available) : 'Model B'
	);
</script>

{#if comparison}
	<div class="space-y-6">
		<h3 class="comparison-detail-title">
			{comparison.article['o:title'] ?? $t.article.titleNotAvailable}
		</h3>

		<!-- Article metadata -->
		<div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
			<div class="comparison-metadata-card">
				<span class="meta-label">{$t.filters.journal}</span>
				<p class="meta-value">{getJournalName(comparison.article)}</p>
			</div>
			<div class="comparison-metadata-card">
				<span class="meta-label">{$t.article.publicationDate}</span>
				<p class="meta-value">{$fmtDate(comparison.article.publication_date)}</p>
			</div>
		</div>

		<!-- Article viewer -->
		{#if comparison.article.iiif_manifest}
			<IIIFViewer
				manifestUrl={comparison.article.iiif_manifest}
				articleUrl={getArticleUrl(comparison.article['o:id'])}
			/>
		{/if}

		<!-- Link to full article -->
		<div class="comparison-metadata-card">
			<span class="meta-label">{$t.article.linkToFullArticle}</span>
			<p class="meta-value">
				<a
					href={getArticleUrl(comparison.article['o:id'])}
					target="_blank"
					rel="noopener noreferrer"
					class="comparison-anchor focus-ring"
				>
					{$t.article.consultOriginalArticle}
				</a>
			</p>
		</div>

		<!-- Overall discrepancy summary -->
		<div class="comparison-section discrepancy-section">
			<div class="section-head">
				<span class="section-eyebrow">{$t.comparison.totalDiscrepancy}</span>
				<span class="badge badge-lg" {...discrepancyAttributes(comparison.discrepancies.totalDiff)}>
					{comparison.discrepancies.totalDiff}
					{comparison.discrepancies.totalDiff === 1
						? $t.comparison.pointDifference
						: $t.comparison.pointsDifference}
				</span>
			</div>
			<div class="diff-grid">
				<div class="diff-cell">
					<div class="diff-cell-label">{$t.comparison.polarity}</div>
					<div
						class="diff-cell-value"
						{...discrepancyAttributes(comparison.discrepancies.polarityDiff)}
					>
						{comparison.discrepancies.polarityDiff > 0
							? `±${comparison.discrepancies.polarityDiff}`
							: '='}
					</div>
				</div>
				<div class="diff-cell">
					<div class="diff-cell-label">{$t.comparison.subjectivity}</div>
					<div
						class="diff-cell-value"
						{...discrepancyAttributes(comparison.discrepancies.subjectivityDiff)}
					>
						{comparison.discrepancies.subjectivityDiff > 0
							? `±${comparison.discrepancies.subjectivityDiff}`
							: '='}
					</div>
				</div>
				<div class="diff-cell">
					<div class="diff-cell-label">{$t.comparison.centrality}</div>
					<div
						class="diff-cell-value"
						{...discrepancyAttributes(comparison.discrepancies.centralityDiff)}
					>
						{comparison.discrepancies.centralityDiff > 0
							? `±${comparison.discrepancies.centralityDiff}`
							: '='}
					</div>
				</div>
			</div>
			{#if selectionNote}
				<p class="selection-note" title={$t.comparison.selectionDiscrepancy}>{selectionNote}</p>
			{/if}
		</div>

		<!-- Centralité Comparison -->
		<div class="comparison-section centrality-section">
			<div class="section-head">
				<span class="section-eyebrow">{$t.analysis.centralitySection}</span>
				<span class="badge" {...discrepancyAttributes(comparison.discrepancies.centralityDiff)}>
					{comparison.discrepancies.centralityDiff > 0
						? `±${comparison.discrepancies.centralityDiff}`
						: '='}
				</span>
			</div>
			<ComparisonPanel
				dimension="centrality"
				{modelAName}
				modelAValue={comparison.modelA?.centralite_islam_musulmans}
				modelAJustification={proseA.centrality}
				{modelBName}
				modelBValue={comparison.modelB?.centralite_islam_musulmans}
				modelBJustification={proseB.centrality}
			/>
		</div>

		<!-- Polarité Comparison -->
		<div class="comparison-section polarity-section">
			<div class="section-head">
				<span class="section-eyebrow">{$t.analysis.polaritySection}</span>
				<span class="badge" {...discrepancyAttributes(comparison.discrepancies.polarityDiff)}>
					{comparison.discrepancies.polarityDiff > 0
						? `±${comparison.discrepancies.polarityDiff}`
						: '='}
				</span>
			</div>
			<ComparisonPanel
				dimension="polarity"
				{modelAName}
				modelAValue={comparison.modelA?.polarite}
				modelAJustification={proseA.polarity}
				{modelBName}
				modelBValue={comparison.modelB?.polarite}
				modelBJustification={proseB.polarity}
			/>
		</div>

		<!-- Subjectivité Comparison -->
		<div class="comparison-section subjectivity-section">
			<div class="section-head">
				<span class="section-eyebrow">{$t.filters.subjectivityScore}</span>
				<span class="badge" {...discrepancyAttributes(comparison.discrepancies.subjectivityDiff)}>
					{comparison.discrepancies.subjectivityDiff > 0
						? `±${comparison.discrepancies.subjectivityDiff}`
						: '='}
				</span>
			</div>
			<ComparisonPanel
				dimension="subjectivity"
				{modelAName}
				modelAValue={comparison.modelA?.subjectivite_score}
				modelAJustification={proseA.subjectivity}
				{modelBName}
				modelBValue={comparison.modelB?.subjectivite_score}
				modelBJustification={proseB.subjectivity}
			/>
		</div>

		<!-- Arbiter (Gemini 3 Pro) Verdict Section - Only shown when arbiter data exists -->
		{#if hasArbiterData}
			<ArbiterSection articleId={comparison.article['o:id']} />
		{/if}

		<!-- The panel arbiter's verdict, for a generation-2 pair whose article it read -->
		{#if panelRow}
			<ArbiterV2VerdictPanel row={panelRow} note={$t.arbiterV2.comparisonNote} />
		{/if}
	</div>
{:else}
	<EmptyState title={$t.article.noArticleSelected} lede={$t.article.selectArticlePrompt} />
{/if}

<style>
	.comparison-detail-title {
		font-family: var(--font-display);
		font-size: clamp(var(--font-size-xl), calc(var(--font-size-lg) + 1vw), var(--font-size-2xl));
		font-weight: 600;
		line-height: 1.15;
		color: var(--text-primary);
		letter-spacing: var(--tracking-snug);
		margin: 0;
		max-width: 60ch;
	}

	.comparison-metadata-card {
		background: var(--surface-subtle);
		border: 1px solid var(--border-subtle);
		padding: var(--space-4);
	}

	.meta-label {
		display: block;
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--text-muted);
	}

	.meta-value {
		font-family: var(--font-sans);
		font-size: var(--font-size-base);
		color: var(--text-primary);
		margin-top: var(--space-2);
	}

	.comparison-anchor {
		display: inline-flex;
		align-items: center;
		font-family: var(--font-mono);
		font-size: var(--font-size-xs);
		font-weight: 500;
		letter-spacing: var(--tracking-wider);
		text-transform: uppercase;
		color: var(--sentiment-comparison-light);
		text-decoration: none;
		border-bottom: 1px solid currentColor;
		padding-bottom: 1px;
		transition: color var(--timing-fast) var(--easing-default);
	}

	.comparison-anchor:hover {
		color: var(--text-primary);
	}

	.comparison-section {
		background: var(--surface-card);
		border: 1px solid var(--border-subtle);
		padding: var(--space-5);
	}

	.discrepancy-section {
		border-top: 2px solid var(--sentiment-discrepancy);
	}

	.centrality-section {
		border-top: 2px solid var(--sentiment-centrality-very-central);
	}

	.polarity-section {
		border-top: 2px solid var(--sentiment-polarity-neutral);
	}

	.subjectivity-section {
		border-top: 2px solid var(--sentiment-subjectivity-3);
	}

	.section-head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: var(--space-3);
		margin-bottom: var(--space-4);
		padding-bottom: var(--space-3);
		border-bottom: 1px solid var(--border-subtle);
	}

	.section-eyebrow {
		font-family: var(--font-mono);
		font-size: var(--font-size-xs);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--text-secondary);
	}

	.badge {
		display: inline-flex;
		align-items: center;
		padding: var(--space-1) var(--space-2-5);
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-wider);
		border-radius: 0;
		border: 1px solid var(--border-default);
		background: var(--surface-subtle);
		color: var(--text-primary);
		font-variant-numeric: tabular-nums;
	}

	.badge-lg {
		padding: var(--space-1) var(--space-2);
		font-size: var(--font-size-eyebrow);
	}

	/* Discrepancy severity comes from utils/discrepancy.ts as a data attribute
	   and resolves through app.css — the component never maps a magnitude to a
	   colour. These previously carried Skeleton `variant-*` class names that no
	   stylesheet defines any more, so they rendered with no severity at all. */
	.badge[data-discrepancy] {
		background: var(--discrepancy-bg);
		border-color: var(--discrepancy-border);
		color: var(--discrepancy-fg);
	}

	.diff-cell-value[data-discrepancy] {
		color: var(--discrepancy-fg);
	}

	.selection-note {
		margin: var(--space-3) 0 0;
		font-size: var(--font-size-xs);
		color: var(--text-muted);
		text-align: center;
	}

	.diff-grid {
		display: grid;
		grid-template-columns: 1fr;
		gap: var(--space-4);
	}

	.diff-cell {
		text-align: center;
		padding: var(--space-3) 0;
		border-top: 1px solid var(--border-subtle);
	}

	.diff-cell:first-child {
		border-top: none;
	}

	.diff-cell-label {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--text-muted);
		margin-bottom: var(--space-2);
	}

	.diff-cell-value {
		font-family: var(--font-mono);
		font-size: var(--font-size-2xl);
		font-weight: 600;
		font-variant-numeric: tabular-nums;
		color: var(--text-primary);
	}

	@media (min-width: 640px) {
		.badge-lg {
			padding: var(--space-1-5) var(--space-3);
			font-size: var(--font-size-xs);
		}

		.diff-grid {
			grid-template-columns: repeat(3, 1fr);
		}

		.diff-cell {
			border-top: none;
			border-left: 1px solid var(--border-subtle);
		}

		.diff-cell:first-child {
			border-left: none;
		}
	}
</style>
