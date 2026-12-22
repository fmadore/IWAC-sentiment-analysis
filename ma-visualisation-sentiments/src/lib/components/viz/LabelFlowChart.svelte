<!--
  LabelFlowChart Component

  The panel-wide extension of AgreementMatrix: adjacent model-label
  transitions, aggregated as a Sankey.

  Adjacent-pair transitions show how labels differ between neighboring model
  columns. Articles merge at each label node; ribbons cannot establish a full
  article trajectory. LabelPatternExplorer preserves those complete patterns.

  Nodes take the dimension's own sentiment ramp, because the bands ARE sentiment
  values; ribbons inherit a translucent blend of their endpoints.
-->
<script lang="ts">
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import Chart from './CitableChart.svelte';
	import { num } from '#lib/i18n/utils.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';

	import { t } from '#lib/i18n/index.js';
	import { sentimentLabel } from '#lib/i18n/utils.js';
	import { getModelDisplayNames } from '#lib/utils/format.js';
	import { tooltipPanel } from '#lib/utils/chartFormatters.js';
	import { datasetState } from '#lib/stores/index.js';
	import {
		buildLabelFlow,
		type AgreementDimension,
		type ConsensusRow
	} from '#lib/utils/consensus.js';
	import {
		polarityColors,
		subjectivityColors,
		centralityColors,
		chartColors,
		CHART_FONT_FLOOR,
		getTooltipConfig
	} from '#lib/utils/chartTheme.js';

	interface LabelFlowChartProps {
		rows: ConsensusRow[];
		models: readonly string[];
		dimension: AgreementDimension;
		includeDeclined: boolean;
	}

	let { rows, models, dimension, includeDeclined }: LabelFlowChartProps = $props();

	// Compact layout follows the chart's own width, not the window's.
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	let flow = $derived(buildLabelFlow(rows, dimension, models.length, includeDeclined));

	let modelNames = $derived(getModelDisplayNames(models, datasetState.availableInGeneration));

	/** The ramp colour for a band, or a neutral grey for a rung the ramp omits. */
	function bandColor(category: string): string {
		if (dimension === 'polarity') {
			return polarityColors[category as keyof typeof polarityColors] ?? chartColors.text.faint;
		}
		if (dimension === 'subjectivity') {
			return (
				subjectivityColors[Number(category) as keyof typeof subjectivityColors] ??
				chartColors.text.faint
			);
		}
		return centralityColors[category as keyof typeof centralityColors] ?? chartColors.text.faint;
	}

	let subjectivityLabels = $derived<Record<string, string>>({
		'1': $t.filters.veryObjectiveScore,
		'2': $t.filters.ratherObjectiveScore,
		'3': $t.filters.mixedScore,
		'4': $t.filters.ratherSubjectiveScore,
		'5': $t.filters.verySubjectiveScore
	});

	function displayCategory(category: string): string {
		return dimension === 'subjectivity'
			? (subjectivityLabels[category] ?? category)
			: $sentimentLabel(category);
	}

	const nodeLabels = $derived(
		Object.fromEntries(
			flow.nodes.map((n) => [n.name, `${modelNames[n.depth]} · ${displayCategory(n.category)}`])
		)
	);
	const flowTotal = $derived(
		flow.links
			.filter((link) => link.source.startsWith('0 '))
			.reduce((sum, link) => sum + link.value, 0)
	);
	const headingSubtitle = $derived(
		`${modelNames.join('  →  ')} · ${$num(flowTotal)} ${$t.common.articles}`
	);
	const heading = useChartCardHeading(() => ({
		title: $t.agreement.flowTitle,
		subtitle: headingSubtitle
	}));

	/**
	 * The Sankey's horizontal frame, in px. The series and the column headings
	 * above it both read this: a heading laid out on its own terms (it used to
	 * be `justify-content: space-between`) drifts from its column.
	 */
	const frame = $derived(
		isMobile ? { left: 8, right: 84, node: 10 } : { left: 24, right: 128, node: 14 }
	);
	/** `.chart-container` pads its canvas; the headings carry the same padding. */
	let headingWidth = $state<number>(0);
	const pitch = $derived(
		(headingWidth - frame.left - frame.right - frame.node) / Math.max(1, models.length - 1)
	);
	/** Below this column width a model name cannot sit over its column, even wrapped. */
	const MIN_NAME_PITCH = 76;
	const numbered = $derived(headingWidth > 0 && pitch < MIN_NAME_PITCH);

	let options = $derived.by(() => {
		const currentT = $t;

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...getTooltipConfig(isMobile),
				trigger: 'item',
				formatter: (params: unknown) => {
					const item = params as {
						dataType?: string;
						name?: string;
						value?: number;
						data?: { sourceLabel?: string; targetLabel?: string; bandLabel?: string };
					};

					const title =
						item.dataType === 'edge'
							? `${item.data?.sourceLabel} → ${item.data?.targetLabel}`
							: (item.data?.bandLabel ?? item.name ?? '');

					return tooltipPanel(
						item.dataType === 'edge' ? 220 : 200,
						`<div style="font-weight:600;margin-bottom:4px;">${title}</div>`,
						`<div>${$num(item.value ?? 0)} ${currentT.agreement.flowArticles}</div>`
					);
				}
			},
			series: [
				{
					type: 'sankey',
					top: isMobile ? 24 : 20,
					bottom: isMobile ? 34 : 40,
					left: frame.left,
					right: frame.right,
					nodeWidth: frame.node,
					nodeGap: isMobile ? 6 : 10,
					// Fixed layout: `justify` would let ECharts reorder the columns, and
					// the columns are the models, in a stated order.
					nodeAlign: 'justify',
					layoutIterations: 0,
					draggable: false,
					emphasis: { focus: 'adjacency' },
					data: flow.nodes.map((node) => ({
						name: node.name,
						bandLabel: `${modelNames[node.depth]} · ${displayCategory(node.category)}`,
						depth: node.depth,
						itemStyle: { color: bandColor(node.category), borderWidth: 0 },
						label: {
							show: !isMobile || node.depth === models.length - 1,
							formatter: () => displayCategory(node.category),
							color: chartColors.text.muted,
							fontSize: CHART_FONT_FLOOR,
							width: frame.right - 8,
							overflow: 'truncate',
							fontFamily: '"Public Sans", sans-serif'
						}
					})),
					links: flow.links.map((link) => {
						const source = flow.nodes.find((node) => node.name === link.source);
						const target = flow.nodes.find((node) => node.name === link.target);
						return {
							source: link.source,
							target: link.target,
							value: link.value,
							sourceLabel: source
								? `${modelNames[source.depth]} · ${displayCategory(source.category)}`
								: link.source,
							targetLabel: target
								? `${modelNames[target.depth]} · ${displayCategory(target.category)}`
								: link.target,
							lineStyle: { color: 'gradient', opacity: 0.28, curveness: 0.5 }
						};
					})
				}
			]
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.agreement.flowTitle} subtitle={headingSubtitle} />
{/if}
{#if flow.nodes.length > 0}
	{#if numbered}
		<!-- No room for names over the columns: number them, and say what the
		     numbers are. -->
		<ol class="flow-key">
			{#each modelNames as name, index (models[index])}
				<li><span class="flow-number" aria-hidden="true">{index + 1}</span> {name}</li>
			{/each}
		</ol>
	{/if}
	<div class="flow-heading" aria-hidden={numbered ? 'true' : undefined}>
		<div
			class="flow-columns"
			bind:clientWidth={headingWidth}
			style="--flow-left: {frame.left}px; --flow-right: {frame.right}px; --flow-node: {frame.node}px; --flow-gaps: {Math.max(
				1,
				models.length - 1
			)}"
		>
			{#each modelNames as name, index (models[index])}
				<span class="flow-column">{numbered ? index + 1 : name}</span>
			{/each}
		</div>
	</div>

	<div
		style="height: {isMobile ? '420px' : '540px'}; position: relative;"
		class="chart-container"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.agreement.flowTitle}
	>
		<Chart chartId="label-flow-chart" {init} {options} />
	</div>

	<p class="chart-note">{$t.agreement.flowNote}</p>
{:else}
	<p class="chart-empty">{$t.table.noFilteredArticles}</p>
{/if}

<ChartDataTable
	columns={[
		{ label: $t.audit.flowFrom },
		{ label: $t.audit.flowTo },
		{ label: $t.audit.count, format: 'integer' }
	]}
	rows={flow.links.map((l) => [nodeLabels[l.source], nodeLabels[l.target], l.value])}
	caption={$t.agreement.flowTitle}
	filenamePrefix="LabelFlowChart"
/>

<style>
	/*
		The column headings live in the DOM rather than in the chart: a Sankey has
		no category axis, and zrender text would not be selectable or translated
		by anything a screen reader reaches.
	*/
	.flow-heading {
		padding-inline: var(--space-2);
	}

	/* One track per gap between columns, so a heading starts exactly where its
	   column does; the last heading takes the inset where the labels go. */
	.flow-columns {
		display: grid;
		grid-template-columns:
			var(--flow-left)
			repeat(
				var(--flow-gaps),
				calc((100% - var(--flow-left) - var(--flow-right) - var(--flow-node)) / var(--flow-gaps))
			)
			minmax(0, 1fr);
		align-items: end;
	}

	.flow-column:first-child {
		grid-column-start: 2;
	}

	.flow-column {
		padding-right: var(--space-2);
		overflow-wrap: anywhere;
	}

	.flow-column,
	.flow-number {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: var(--font-weight-semibold);
		letter-spacing: var(--tracking-wide);
		text-transform: uppercase;
		color: var(--text-muted);
	}

	.flow-key {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-1) var(--space-3);
		margin: 0 0 var(--space-3);
		padding: 0 var(--space-2);
		list-style: none;
		font-size: var(--font-size-xs);
		color: var(--text-secondary);
	}

	@media (min-width: 640px) {
		.flow-heading {
			padding-inline: var(--space-4);
		}
	}
</style>
