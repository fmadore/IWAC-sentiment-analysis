<!--
  JudgeDissentOutcomes

  For each model, the articles where it stands alone across the neutral line,
  and whether the judge's own rating fell on its side. This is what a second
  judge is for: the published arbiter never reads its own developer's model, so
  it cannot say anything about the reversals only that model creates.

  The table is a tally of dissents upheld, not of quality, and it lists every
  model so that the one of interest is read against the others: an "upheld in
  12 of 45" means nothing without knowing how often other dissents were.
-->
<script lang="ts">
	import { num, pct } from '#lib/i18n/utils.js';
	import { t } from '#lib/i18n/index.js';
	import { datasetState } from '#lib/stores/datasets.svelte.js';
	import type { DatasetId } from '#lib/types/data.js';
	import { fillTemplate } from '#lib/utils/fillTemplate.js';
	import type { DissentOutcome } from '#lib/utils/judgeComparison.js';
	import ShareSwatch from '#lib/components/common/ShareSwatch.svelte';

	interface JudgeDissentOutcomesProps {
		outcomes: DissentOutcome[];
		/** The models the published arbiter could not read. */
		focusIds: readonly DatasetId[];
		/** The models withheld from this judge. */
		withheldIds: readonly DatasetId[];
	}

	let { outcomes, focusIds, withheldIds }: JudgeDissentOutcomesProps = $props();

	const nameOf = (id: DatasetId) => datasetState.getById(id)?.name ?? id;

	const focus = $derived(
		outcomes
			.filter((outcome) => focusIds.includes(outcome.modelId))
			.map((outcome) =>
				fillTemplate($t.judges.dissentFocus, {
					model: nameOf(outcome.modelId),
					total: $num(outcome.total),
					negative: $num(outcome.negative),
					positive: $num(outcome.positive),
					upheld: $num(outcome.upheld.successes)
				})
			)
	);
</script>

<h2 class="title">{$t.judges.dissentTitle}</h2>
{#each focus as sentence (sentence)}<p class="focus">{sentence}</p>{/each}
<p class="lede">{$t.judges.dissentLede}</p>

<div class="scroll-shadow-x">
	<table class="judge-table">
		<caption class="sr-only">{$t.judges.dissentTitle}</caption>
		<thead>
			<tr>
				<th scope="col">{$t.arbiterV2.matchModel}</th>
				<th scope="col">{$t.judges.dissentAlone}</th>
				<th scope="col">{$t.judges.dissentUpheld}</th>
				<th scope="col">{$t.judges.dissentNeither}</th>
				<th scope="col">{$t.judges.dissentAgainst}</th>
			</tr>
		</thead>
		<tbody>
			{#each outcomes as outcome (outcome.modelId)}
				<tr data-focus={focusIds.includes(outcome.modelId)}>
					<th scope="row">
						<span class="model">
							<ShareSwatch color={datasetState.getById(outcome.modelId)?.color} />
							{nameOf(outcome.modelId)}
						</span>
						{#if withheldIds.includes(outcome.modelId)}
							<span class="detail">{$t.judges.withheld}</span>
						{/if}
					</th>
					<td>
						{$num(outcome.total)}
						<span class="detail">
							{fillTemplate($t.judges.dissentSplit, {
								negative: $num(outcome.negative),
								positive: $num(outcome.positive)
							})}
						</span>
					</td>
					<td>
						<strong>{$num(outcome.upheld.successes)}</strong>
						({$pct(outcome.upheld.share ?? 0, 0)})
						<span class="detail">
							{$t.arbiterV2.interval}
							{$pct(outcome.upheld.low, 0)}–{$pct(outcome.upheld.high, 0)}
						</span>
					</td>
					<td>{$num(outcome.neither)}</td>
					<td>{$num(outcome.against)}</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.title {
		font-family: var(--font-display);
		font-size: var(--font-size-lg);
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
		margin: 0 0 var(--space-2);
	}

	.focus,
	.lede {
		margin: 0 0 var(--space-3);
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-muted);
		max-width: var(--prose-width);
	}

	.focus {
		color: var(--text-primary);
	}

	.model {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
	}

	tr[data-focus='true'] > * {
		background: var(--sentiment-arbiter-bg);
	}
</style>
