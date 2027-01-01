<!--
  ComparisonPanel Component

  A side-by-side comparison panel showing two model analyses for a sentiment dimension.
  Used in ComparisonDetail to display centrality, polarity, and subjectivity comparisons.
-->
<script lang="ts">
	import SentimentBadge from '#lib/components/common/SentimentBadge.svelte';
	import JustificationLoadError from '#lib/components/common/JustificationLoadError.svelte';
	import { t } from '#lib/i18n/index.js';
	import { comparisonState, justificationStatusOf } from '#lib/stores/index.js';
	import type { DatasetId } from '#lib/types/data.js';

	interface ComparisonPanelProps {
		dimension: 'polarity' | 'subjectivity' | 'centrality';
		modelAName?: string;
		modelAValue: string | number | null | undefined;
		modelAJustification?: string | null;
		modelBName?: string;
		modelBValue: string | number | null | undefined;
		modelBJustification?: string | null;
		/**
		 * The article and the two models whose prose this shows, so a failed
		 * justification shard reads as a load error with a Retry rather than
		 * as missing prose. When omitted they come from the selected comparison,
		 * which is what ComparisonDetail renders.
		 */
		articleId?: string | number;
		modelAId?: DatasetId;
		modelBId?: DatasetId;
		/** Tighter spacing for constrained contexts (e.g. modals) */
		compact?: boolean;
	}

	let {
		dimension,
		modelAName = 'Model A',
		modelAValue,
		modelAJustification,
		modelBName = 'Model B',
		modelBValue,
		modelBJustification,
		articleId,
		modelAId,
		modelBId,
		compact = false
	}: ComparisonPanelProps = $props();

	const selected = $derived(comparisonState.selected);
	const resolvedArticleId = $derived(articleId ?? selected?.article['o:id']);
	const resolvedModelAId = $derived(modelAId ?? selected?.modelAId);
	const resolvedModelBId = $derived(modelBId ?? selected?.modelBId);
</script>

<!--
  One side's prose. Prose wins whatever the status says. Otherwise: a failed
  shard is a load error with a Retry; a loaded shard with no value is a model
  that gave no reason; anything else is still loading. Without ids to ask the
  store about, an empty value keeps the plain no-reason wording.
-->
{#snippet reason(
	justification: string | null | undefined,
	datasetId: DatasetId | undefined,
	modelName: string
)}
	{const status = $derived(
		justification || !datasetId || resolvedArticleId === undefined
			? null
			: justificationStatusOf(datasetId, resolvedArticleId)
	)}
	{#if justification}
		<blockquote class="justification" lang="fr">{justification}</blockquote>
	{:else if status?.status === 'error' && datasetId && resolvedArticleId !== undefined}
		<JustificationLoadError {datasetId} articleId={resolvedArticleId} {modelName} />
	{:else if status?.status === 'loading'}
		<p class="justification-empty" role="status">{$t.article.justificationLoading}</p>
	{:else}
		<p class="justification-empty">{$t.article.justificationEmpty}</p>
	{/if}
{/snippet}

<div class="comparison-panel-grid" data-compact={compact ? 'true' : undefined}>
	<div class="comparison-panel">
		<div class="comparison-panel-head">
			<span class="model-label">{modelAName}</span>
			<SentimentBadge type={dimension} value={modelAValue} size="sm" />
		</div>
		{@render reason(modelAJustification, resolvedModelAId, modelAName)}
	</div>

	<div class="comparison-panel">
		<div class="comparison-panel-head">
			<span class="model-label">{modelBName}</span>
			<SentimentBadge type={dimension} value={modelBValue} size="sm" />
		</div>
		{@render reason(modelBJustification, resolvedModelBId, modelBName)}
	</div>
</div>

<style>
	.comparison-panel-grid {
		display: grid;
		grid-template-columns: 1fr;
		gap: var(--space-5);
	}

	@media (min-width: 1024px) {
		.comparison-panel-grid {
			grid-template-columns: 1fr 1fr;
		}
	}

	.comparison-panel {
		background: var(--surface-subtle);
		border: 1px solid var(--border-subtle);
		padding: var(--space-4);
	}

	.comparison-panel-grid[data-compact='true'] {
		gap: var(--space-3);
	}

	.comparison-panel-grid[data-compact='true'] .comparison-panel {
		padding: var(--space-4);
	}

	.comparison-panel-head {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		margin-bottom: var(--space-3);
		padding-bottom: var(--space-3);
		border-bottom: 1px solid var(--border-subtle);
	}

	.model-label {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: 600;
		letter-spacing: var(--tracking-widest);
		text-transform: uppercase;
		color: var(--text-secondary);
	}

	.justification {
		position: relative;
		font-family: var(--font-display);
		font-size: var(--font-size-base);
		font-style: italic;
		line-height: 1.65;
		color: var(--text-secondary);
		padding-left: var(--space-6);
		margin: 0;
	}

	.justification::before {
		content: '\201C';
		position: absolute;
		top: -0.5rem;
		left: 0;
		font-family: var(--font-display);
		font-size: var(--size-quote-glyph);
		font-style: normal;
		line-height: 1;
		color: var(--sentiment-comparison-light);
	}

	.justification-empty {
		font-family: var(--font-sans);
		font-size: var(--font-size-sm);
		font-style: italic;
		color: var(--text-muted);
		margin: 0;
	}

	@media (min-width: 640px) {
		.comparison-panel {
			padding: var(--space-5);
		}

		.justification {
			font-size: var(--font-size-base);
		}
	}
</style>
