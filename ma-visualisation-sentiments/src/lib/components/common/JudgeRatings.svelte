<!--
  JudgeRatings

  One article's own ratings from every judge that read it, side by side. It
  sits above the verdicts in the detail dialog so a reader sees first whether
  the judges agree. The preferred analyses are left out on purpose: each
  judge's letters name different models.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.js';
	import { ARBITER_V2_DIMENSIONS, type ArbiterV2Row } from '#lib/utils/arbiterV2.js';
	import SentimentBadge from './SentimentBadge.svelte';

	let { ratings }: { ratings: Array<{ name: string; row: ArbiterV2Row }> } = $props();
</script>

<section class="ratings">
	<h3 class="heading">{$t.judges.bothTitle}</h3>
	<div class="scroll-shadow-x">
		<table class="judge-table">
			<caption class="sr-only">{$t.judges.bothTitle}</caption>
			<thead>
				<tr>
					<th scope="col">{$t.judges.dimension}</th>
					{#each ratings as { name } (name)}<th scope="col">{name}</th>{/each}
				</tr>
			</thead>
			<tbody>
				{#each ARBITER_V2_DIMENSIONS as dimension (dimension)}
					<tr>
						<th scope="row">{$t.arbiterV2[dimension]}</th>
						{#each ratings as { name, row } (name)}
							{const score = $derived(row.evaluation.arbiter[dimension].score)}
							<td>
								<SentimentBadge
									type={dimension}
									value={dimension === 'subjectivity' ? Number(score) : score}
									size="sm"
								/>
							</td>
						{/each}
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</section>

<style>
	.ratings {
		background: var(--surface-card);
		border: 1px solid var(--border-subtle);
		border-top: 2px solid var(--sentiment-arbiter);
		padding: var(--space-5);
	}

	.heading {
		font-family: var(--font-display);
		font-size: var(--font-size-lg);
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
		margin: 0 0 var(--space-3);
	}
</style>
