<script lang="ts">
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import Chart from './CitableChart.svelte';
	import { init } from '#lib/utils/echartsSetup.js';
	import {
		escapeHtml,
		tooltipHeader,
		tooltipPanel,
		tooltipRow
	} from '#lib/utils/chartFormatters.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';
	import PartialYearNote from './PartialYearNote.svelte';

	import { articleState } from '#lib/stores/index.js';
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import { t } from '#lib/i18n/index.js';
	import { dec, num, sentimentLabel } from '#lib/i18n/utils.js';
	import { isLowN, LOW_N_THRESHOLD } from '#lib/utils/stats.js';
	import DatasetBadge from '../ui/DatasetBadge.svelte';
	import {
		aggregateCentralityHeatmap,
		HEATMAP_CENTRALITY_VALUES,
		HEATMAP_CENTRALITY_MIN,
		HEATMAP_CENTRALITY_MAX
	} from '#lib/utils/centralityHeatmap.js';

	// Import centralized chart theme
	import {
		centralityColors,
		getTooltipConfig,
		getAxisLineStyle,
		getAxisLabelStyle,
		getVisualMapConfig,
		chartColors
	} from '#lib/utils/chartTheme.js';

	const heatmapColors = HEATMAP_CENTRALITY_VALUES.map((label) => centralityColors[label]);
	const centralityLabels = $derived(
		HEATMAP_CENTRALITY_VALUES.map((label) => $sentimentLabel(label))
	);
	// Compact layout follows the chart's own width, not the window's.
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));
	const aggregate = $derived(
		aggregateCentralityHeatmap(articleState.filtered, viewOptionsState.heatmapMinCount)
	);
	/** Cells resting on few ratings, marked rather than hidden: one article can recolour them. */
	const thinCells = $derived(aggregate.heatmapData.filter(([, , , count]) => isLowN(count)));
	const headingSubtitle = $derived(
		`${$num(aggregate.articlesAnalyzed)} ${$t.charts.articlesAnalyzed}`
	);
	const heading = useChartCardHeading(() => ({
		title: $t.charts.centralityHeatmap,
		subtitle: headingSubtitle
	}));
	let options = $derived.by(() => {
		const { countries, years, heatmapData } = aggregate;
		const currentTranslations = $t;
		const tooltipConfig = getTooltipConfig(isMobile);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				position: 'top',
				formatter: function (params: unknown) {
					const p = params as { data?: [number, number, number, number] };
					if (!p.data || p.data.length < 3) {
						return `<div style="font-weight:600;">${currentTranslations.messages.noData}</div>`;
					}

					const [yearIndex, countryIndex, value, count] = p.data;
					const year = years[yearIndex];
					const country = countries[countryIndex];

					if (value === undefined || value === null) {
						return tooltipPanel(
							140,
							tooltipHeader(`${country} - ${year}`),
							`<div style="opacity:0.7;">${escapeHtml(currentTranslations.messages.noData)}</div>`
						);
					}

					const centralityLabel =
						centralityLabels[Math.round(value) - HEATMAP_CENTRALITY_MIN] ||
						currentTranslations.messages.noData;

					return tooltipPanel(
						160,
						tooltipHeader(`${country} - ${year}`),
						tooltipRow(currentTranslations.filters.averageCentrality, $dec(value, 2)),
						tooltipRow(`${currentTranslations.audit.count} (n)`, $num(count)),
						tooltipRow(currentTranslations.filters.level, escapeHtml(centralityLabel))
					);
				}
			},
			grid: {
				height: '55%',
				top: isMobile ? '6%' : '4%',
				left: isMobile ? '12%' : '8%',
				right: isMobile ? '8%' : '6%'
			},
			xAxis: {
				type: 'category',
				data: years,
				splitArea: {
					show: true,
					areaStyle: {
						color: [chartColors.background.stripe, 'transparent']
					}
				},
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					rotate: isMobile ? 45 : 0
				},
				axisLine: getAxisLineStyle()
			},
			yAxis: {
				type: 'category',
				data: countries,
				splitArea: {
					show: true,
					areaStyle: {
						color: [chartColors.background.stripe, 'transparent']
					}
				},
				axisLabel: getAxisLabelStyle(isMobile),
				axisLine: getAxisLineStyle()
			},
			visualMap: {
				...getVisualMapConfig(
					isMobile,
					HEATMAP_CENTRALITY_MIN,
					HEATMAP_CENTRALITY_MAX,
					heatmapColors
				),
				dimension: 2,
				seriesIndex: 0,
				text: [centralityLabels.at(-1), centralityLabels[0]]
			},
			series: [
				{
					name: currentTranslations.filters.centrality,
					type: 'heatmap',
					data: heatmapData,
					label: {
						show: false
					},
					emphasis: {
						itemStyle: {
							shadowBlur: 15,
							shadowColor: 'rgba(0, 0, 0, 0.4)', // hover halo, between chartColors.shadow default/emphasis
							borderColor: chartColors.border.strong,
							borderWidth: 2
						}
					},
					itemStyle: {
						borderColor: 'rgba(15, 23, 42, 0.8)',
						borderWidth: 1,
						borderRadius: 2
					}
				},
				{
					id: 'low-n',
					type: 'scatter',
					data: thinCells.map(([x, y]) => [x, y]),
					symbolSize: isMobile ? 3 : 4,
					silent: true,
					tooltip: { show: false },
					itemStyle: {
						color: chartColors.text.primary,
						borderColor: chartColors.background.dark,
						borderWidth: 1
					},
					z: 3
				}
			]
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.charts.centralityHeatmap} subtitle={headingSubtitle} />
{/if}
{#if articleState.filtered.length > 0}
	<div class="chart-toolbar">
		<DatasetBadge size="sm" />
		<label class="sample-control">
			<span>{$t.heatmap.minimumCount}</span>
			<input
				type="number"
				min="0"
				max="1000"
				step="1"
				value={viewOptionsState.heatmapMinCount}
				onchange={(event) => {
					const value = event.currentTarget.valueAsNumber;
					if (Number.isInteger(value) && value >= 0 && value <= 1000) {
						viewOptionsState.heatmapMinCount = value;
					} else {
						event.currentTarget.value = String(viewOptionsState.heatmapMinCount);
					}
				}}
			/>
		</label>
	</div>
	<p class="heatmap-note">{$t.heatmap.scaleNote}</p>
	{#if thinCells.length > 0}
		<p class="heatmap-note">
			{$t.heatmap.lowSampleNote
				.replace('{count}', $num(thinCells.length))
				.replace('{total}', $num(aggregate.heatmapData.length))
				.replace('{min}', $num(LOW_N_THRESHOLD))}
		</p>
	{/if}
	{#if aggregate.hiddenCellCount > 0}
		<p class="heatmap-note" role="status">
			{$t.heatmap.hiddenCells.replace('{count}', $num(aggregate.hiddenCellCount))}
		</p>
	{/if}

	<div
		style="height: {isMobile ? '500px' : '600px'}; position: relative;"
		class="chart-container p-2 sm:p-4"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.charts.centralityHeatmap}
	>
		<Chart chartId="centrality-heatmap" {init} {options} />
	</div>
	<PartialYearNote lastYear={aggregate.years.at(-1)} />
	<ChartDataTable
		columns={[
			{ label: $t.filters.country },
			{ label: $t.audit.year },
			{ label: $t.filters.centrality, format: 'decimal', digits: 2 },
			{ label: $t.audit.count, format: 'integer' }
		]}
		rows={aggregate.cells.map((cell) => [cell.country, cell.year, cell.meanCentrality, cell.count])}
		caption={$t.charts.centralityHeatmap}
		filenamePrefix="centrality-by-country-year"
	/>
{:else}
	<p class="chart-empty">{$t.table.noFilteredArticles}</p>
{/if}

<style>
	.sample-control {
		display: flex;
		align-items: center;
		gap: var(--gap-inline);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
	}

	.sample-control input {
		width: 8ch;
		padding: var(--space-1) var(--space-2);
		border: 1px solid var(--border-default);
		border-radius: var(--radius-panel);
		background: var(--surface-nested);
		color: var(--text-primary);
	}

	.heatmap-note {
		font-size: var(--font-size-sm);
		color: var(--text-muted);
		line-height: var(--line-height-relaxed);
		margin: var(--space-2) 0;
	}
</style>
