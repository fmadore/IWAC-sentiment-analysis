<!--
  JustificationLoadError

  The compact failed-load state for one model's justification prose, shown
  where that prose would sit (issue 249). The model's ratings are on screen
  beside it, so it must never read as "no ratings": it names the model and
  offers a Retry that re-requests that model's shard only
  (`retryJustifications`). The store clears the failure the moment the retry
  starts, so the caller swaps this for its loading line on its own; no busy
  flag is kept here.

  `role="status"` rather than ErrorNotice's `alert`: a comparison shows one per
  dimension, and three assertive interruptions for one failed file is noise.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.js';
	import { retryJustifications } from '#lib/stores/index.js';
	import type { DatasetId } from '#lib/types/data.js';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';

	interface Props {
		datasetId: DatasetId;
		articleId: string | number;
		/** The model's display name, for the message. */
		modelName: string;
	}

	let { datasetId, articleId, modelName }: Props = $props();

	function retry() {
		retryJustifications(datasetId, [articleId]).catch((error) =>
			console.error(`Retrying ${datasetId} justification failed:`, error)
		);
	}
</script>

<div class="justification-error" role="status">
	<span class="justification-error-icon" aria-hidden="true"><CircleAlert size={14} /></span>
	<p class="justification-error-message">
		{$t.article.justificationLoadError.replace('{model}', modelName)}
	</p>
	<button type="button" class="justification-retry focus-ring" onclick={retry}>
		{$t.messages.retry}
	</button>
</div>

<style>
	.justification-error {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: var(--space-2) var(--space-3);
	}

	.justification-error-icon {
		display: inline-flex;
		flex-shrink: 0;
		color: var(--status-error);
	}

	.justification-error-message {
		flex: 1 1 12rem;
		margin: 0;
		font-family: var(--font-sans);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
	}

	.justification-retry {
		display: inline-flex;
		align-items: center;
		min-height: var(--size-control-sm);
		padding: var(--space-1) var(--space-3);
		border-radius: var(--radius-panel);
		background: var(--surface-card);
		border: 1px solid var(--border-strong);
		color: var(--text-primary);
		font-family: var(--font-sans);
		font-size: var(--font-size-sm);
		font-weight: var(--font-weight-medium);
		cursor: pointer;
		transition: background-color var(--timing-fast) var(--easing-default);
	}

	.justification-retry:hover {
		background: var(--surface-card-hover);
	}

	@media (prefers-reduced-motion: reduce) {
		.justification-retry {
			transition: none;
		}
	}
</style>
