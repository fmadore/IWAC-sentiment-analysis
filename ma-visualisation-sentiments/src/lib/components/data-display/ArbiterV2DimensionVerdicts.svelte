<!--
  ArbiterV2DimensionVerdicts

  Which analysis the panel arbiter found closest, per dimension: three bars,
  then one table that is their shared legend and holds every count. Each bar
  used to repeat the whole legend under itself, the same seven names three
  times over.

  The table grows a row per model; nothing here counts them.
-->
<script lang="ts">
	import type { ArbiterV2Statistics } from '#lib/stores/arbiterV2.svelte.js';
	import { datasetState } from '#lib/stores/datasets.svelte.js';
	import { num, pct } from '#lib/i18n/utils.js';
	import { t } from '#lib/i18n/index.js';
	import ShareBar, { type ShareSegment } from '#lib/components/common/ShareBar.svelte';
	import ShareSwatch from '#lib/components/common/ShareSwatch.svelte';

	let { stats }: { stats: ArbiterV2Statistics } = $props();

	/** One per model, then the two non-answers. The same keys on every dimension. */
	const verdicts = $derived<Omit<ShareSegment, 'count'>[]>([
		...stats.models.map((model) => ({
			key: model.modelId,
			label: `${model.name} (${model.label.toUpperCase()})`,
			color: datasetState.getById(model.modelId)?.color
		})),
		{ key: 'multiple', label: $t.arbiterV2.multiple, pattern: 'hatch' },
		{ key: 'none', label: $t.arbiterV2.none, pattern: 'hatch' }
	]);

	type Breakdown = ArbiterV2Statistics['dimensions'][number];

	function countOf(breakdown: Breakdown, key: string): number {
		if (key === 'multiple' || key === 'none') return breakdown[key];
		return breakdown.byModel[key] ?? 0;
	}

	const segmentsOf = (breakdown: Breakdown): ShareSegment[] =>
		verdicts.map((verdict) => ({ ...verdict, count: countOf(breakdown, verdict.key) }));

	const totalOf = (breakdown: Breakdown): number =>
		segmentsOf(breakdown).reduce((sum, segment) => sum + segment.count, 0);
</script>

<div class="bars">
	{#each stats.dimensions as breakdown (breakdown.dimension)}
		<div class="bar-row">
			<span class="dimension-name">{$t.arbiterV2[breakdown.dimension]}</span>
			<ShareBar
				segments={segmentsOf(breakdown)}
				label={$t.arbiterV2[breakdown.dimension]}
				legend="none"
			/>
		</div>
	{/each}
</div>

<div class="scroll-shadow-x">
	<table class="verdict-table">
		<caption class="sr-only">{$t.arbiterV2.byDimension}</caption>
		<thead>
			<tr>
				<th scope="col">{$t.arbiterV2.verdict}</th>
				{#each stats.dimensions as breakdown (breakdown.dimension)}
					<th scope="col" class="figure">{$t.arbiterV2[breakdown.dimension]}</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each verdicts as verdict (verdict.key)}
				<tr>
					<th scope="row">
						<!-- Flex on an inner wrapper: on the <th> it would override
						     display: table-cell and collapse the row. -->
						<span class="verdict-name">
							<ShareSwatch color={verdict.color} pattern={verdict.pattern} />
							{verdict.label}
						</span>
					</th>
					{#each stats.dimensions as breakdown (breakdown.dimension)}
						{const count = $derived(countOf(breakdown, verdict.key))}
						{const total = $derived(totalOf(breakdown))}
						<td class="figure">
							<strong>{$num(count)}</strong>
							<span class="share">{$pct(total > 0 ? count / total : 0, 1)}</span>
						</td>
					{/each}
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.bars {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
		margin-bottom: var(--space-4);
	}

	.bar-row {
		display: grid;
		grid-template-columns: 1fr;
		gap: var(--space-1);
		align-items: center;
	}

	.dimension-name,
	.verdict-table thead th {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		letter-spacing: var(--tracking-wider);
		text-transform: uppercase;
		color: var(--text-muted);
	}

	.verdict-table {
		width: 100%;
		border-collapse: collapse;
		font-size: var(--font-size-sm);
		font-variant-numeric: tabular-nums;
	}

	.verdict-table th,
	.verdict-table td {
		padding: var(--space-1-5) var(--space-3) var(--space-1-5) 0;
		border-bottom: 1px solid var(--border-subtle);
		text-align: left;
		font-weight: 400;
	}

	.verdict-table .figure {
		padding: var(--space-1-5) 0 var(--space-1-5) var(--space-3);
		text-align: right;
		white-space: nowrap;
	}

	.verdict-name {
		display: flex;
		align-items: center;
		gap: var(--space-2);
		color: var(--text-secondary);
	}

	.figure strong {
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
	}

	.share {
		display: block;
		font-size: var(--font-size-xs);
		color: var(--text-muted);
	}

	@media (min-width: 640px) {
		.bar-row {
			grid-template-columns: 10rem 1fr;
			gap: var(--space-4);
		}

		.share {
			display: inline-block;
			min-width: 7ch;
			margin-left: var(--space-1);
		}
	}
</style>
