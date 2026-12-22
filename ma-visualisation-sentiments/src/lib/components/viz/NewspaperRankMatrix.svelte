<!--
  NewspaperRankMatrix Component

  The newspaper ranking above, once per model of the panel: a row per
  newspaper, a column per model, the rank printed in the cell and carried by
  its shade. The ranking chart says in a note that other models order the
  newspapers differently; this shows by how much, and for which ones.

  A matrix rather than a bump chart: thirty-eight lines crossing between six
  axes cannot be followed, while a cell that breaks its row's shade is seen at
  once.

  Reads the corpus filters only. Filtering by the selected model's labels would
  pick the articles by the ratings the columns compare.
-->
<script lang="ts">
	import type { EChartsOption } from 'echarts';
	import { articleState, datasetState } from '#lib/stores/index.js';
	import { filterState } from '#lib/stores/filters.svelte.js';
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
	import { t } from '#lib/i18n/index.js';
	import { dec, num, pct } from '#lib/i18n/utils.js';
	import { datasetReadiness } from '#lib/utils/datasetReadiness.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import { tooltipHeader, tooltipPanel, tooltipRow } from '#lib/utils/chartFormatters.js';
	import {
		getAxisLabelStyle,
		getAxisLineStyle,
		getRowLabelStyle,
		getTooltipConfig,
		sequentialShareRamp
	} from '#lib/utils/chartTheme.js';
	import { heatmapCell, labelledCells } from '#lib/utils/heatmapChart.js';
	import {
		isProportionMeasure,
		rankAcrossModels,
		type PanelRankRow
	} from '#lib/utils/newspaperRanking.js';
	import { corpusSlice } from '#lib/utils/researchTimeline.js';
	import { median } from '#lib/utils/stats.js';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import DatasetLoadError from '../common/DatasetLoadError.svelte';
	import LoadingState from '../common/LoadingState.svelte';
	import Chart from './CitableChart.svelte';
	import ChartHeading from './ChartHeading.svelte';

	let { minArticles = 30 }: { minArticles?: number } = $props();

	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	const measure = $derived(viewOptionsState.rankingMeasure);
	const isShare = $derived(isProportionMeasure(measure));
	const show = (value: number) => (isShare ? $pct(value, 1) : $dec(value, 2));

	const modelIds = $derived(datasetIdsOf(datasetState.generation));
	const names = $derived(modelIds.map((id) => datasetState.getById(id)?.name ?? id));
	const readiness = $derived(datasetReadiness(modelIds, articleState.loadStates));
	const ranking = $derived(
		readiness.ready
			? rankAcrossModels(
					modelIds.map((id) => corpusSlice(articleState.datasets[id] ?? [], filterState)),
					measure,
					minArticles
				)
			: { rows: [], excluded: 0 }
	);
	const rows = $derived(ranking.rows);
	const typicalRange = $derived(median(rows.map((row) => row.range)) ?? 0);

	const headingSubtitle = $derived(
		$t.ranking.matrixSubtitle
			.replace('{count}', $num(rows.length))
			.replace('{min}', $num(minArticles))
	);
	const heading = useChartCardHeading(() => ({
		title: $t.ranking.matrixTitle,
		subtitle: headingSubtitle
	}));

	/** Columns after the models', printed but not shaded. A phone has room for the range only. */
	const summaries = $derived([
		...(isMobile
			? []
			: [{ label: $t.ranking.medianRank, value: (row: PanelRankRow) => row.median }]),
		{ label: $t.ranking.rankRange, value: (row: PanelRankRow) => row.range }
	]);
	const columns = $derived([...names, ...summaries.map((summary) => summary.label)]);

	const options = $derived.by(() => {
		const currentT = $t;
		// Category axes fill from the bottom; rows arrive best rank first.
		const ordered = [...rows].reverse();
		const topAxis = {
			type: 'category' as const,
			position: 'top' as const,
			data: columns,
			axisLine: { show: false },
			axisTick: { show: false },
			axisLabel: {
				...getAxisLabelStyle(isMobile),
				interval: 0,
				rotate: isMobile ? 60 : 0,
				width: isMobile ? 90 : Math.max(60, ((containerWidth ?? 900) - 230) / columns.length - 8),
				overflow: isMobile ? ('truncate' as const) : ('break' as const)
			}
		};
		const plain = summaries.flatMap((summary, offset) =>
			ordered.map((row, y) => ({
				value: [names.length + offset, y, summary.value(row)],
				visualMap: false,
				itemStyle: { color: 'transparent' }
			}))
		);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...getTooltipConfig(isMobile),
				trigger: 'item',
				formatter: (params: unknown) => {
					const [x, y] = (params as { value: [number, number, number] }).value;
					const row = ordered[y];
					if (!row) return '';
					const model = names[x];
					return tooltipPanel(
						220,
						tooltipHeader(row.newspaper),
						...(model
							? [
									tooltipRow(currentT.historyResearch.model, model),
									tooltipRow(currentT.ranking.rank, $num(row.ranks[x])),
									tooltipRow(currentT.chartData.mean, show(row.means[x])),
									tooltipRow(currentT.common.articles, $num(row.counts[x]))
								]
							: []),
						tooltipRow(currentT.ranking.medianRank, $num(row.median)),
						tooltipRow(currentT.ranking.rankRange, $num(row.range))
					);
				}
			},
			grid: { top: 8, bottom: 8, left: 8, right: 8, containLabel: true },
			xAxis: topAxis,
			yAxis: {
				type: 'category',
				data: ordered.map((row) => row.newspaper),
				axisLabel: getRowLabelStyle(isMobile),
				axisLine: getAxisLineStyle(),
				axisTick: { show: false }
			},
			visualMap: {
				show: false,
				min: 1,
				max: Math.max(2, rows.length),
				dimension: 2,
				seriesIndex: 0,
				// Rank 1 is the highest mean, so the bright end of the ramp.
				inRange: { color: [...sequentialShareRamp].reverse() }
			},
			series: [
				{
					...labelledCells(([, , figure]) => $num(figure)),
					name: currentT.ranking.rank,
					data: [
						...ordered.flatMap((row, y) =>
							row.ranks.map((rank, x) =>
								heatmapCell([x, y, rank], 1 - (rank - 1) / Math.max(1, rows.length - 1))
							)
						),
						...plain
					]
				}
			]
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.ranking.matrixTitle} subtitle={headingSubtitle} />
{/if}
{#if readiness.failed.length > 0}
	<DatasetLoadError ids={readiness.failed} />
{:else if !readiness.ready}
	<LoadingState />
{:else if rows.length > 1}
	<div
		style="height: {rows.length * (isMobile ? 22 : 24) +
			(isMobile ? 110 : 64)}px; position: relative;"
		class="chart-container"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.ranking.matrixTitle}
	>
		<Chart chartId="newspaper-rank-matrix" {init} {options} />
	</div>
	<ChartDataTable
		columns={[
			{ label: $t.chartData.newspaper },
			...names.flatMap((name) => [
				{ label: `${name} — ${$t.ranking.rank}`, format: 'integer' as const },
				{
					label: `${name} — ${$t.chartData.mean}`,
					...(isShare
						? { format: 'percent' as const, digits: 1 }
						: { format: 'decimal' as const, digits: 3 })
				},
				{ label: `${name} — ${$t.chartData.articles}`, format: 'integer' as const }
			]),
			{ label: $t.ranking.medianRank, format: 'decimal', digits: 1 },
			{ label: $t.ranking.rankRange, format: 'integer' }
		]}
		rows={rows.map((row) => [
			row.newspaper,
			...row.ranks.flatMap((rank, index) => [rank, row.means[index], row.counts[index]]),
			row.median,
			row.range
		])}
		filenamePrefix="iwac-newspaper-ranks-by-model"
		caption={$t.ranking.matrixCaption}
	/>
	<p class="chart-note">
		{$t.ranking.matrixReading.replace('{range}', $num(Math.ceil(typicalRange)))}
	</p>
	<p class="chart-note">{$t.ranking.matrixFilters}</p>
{:else}
	<p class="chart-empty">{$t.ranking.matrixEmpty.replace('{min}', $num(minArticles))}</p>
{/if}
