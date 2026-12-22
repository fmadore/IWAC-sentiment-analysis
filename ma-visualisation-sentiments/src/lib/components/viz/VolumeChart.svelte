<!--
  VolumeChart Component

  Yearly article volume per country, as stacked areas or plain lines.
-->
<script lang="ts">
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import Chart from './CitableChart.svelte';
	import { init } from '#lib/utils/echartsSetup.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';

	import { articleState, datasetState } from '#lib/stores/index.js';
	import { t, currentLanguage } from '#lib/i18n/index.js';
	import { articleCount } from '#lib/i18n/utils.js';
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import ChartTypeToggle from './ChartTypeToggle.svelte';
	import AreaChartIcon from '@lucide/svelte/icons/area-chart';
	import LineChartIcon from '@lucide/svelte/icons/line-chart';
	import { createTrendTooltipFormatter } from '#lib/utils/chartFormatters.js';
	import { aggregateByCountryAndYear, countryOrder } from '#lib/utils/chartAggregators.js';

	import PartialYearNote from './PartialYearNote.svelte';
	// Import centralized chart theme
	import {
		seriesColorPalette,
		getTooltipConfig,
		getLegendConfig,
		getAxisLineStyle,
		getAxisPointerConfig,
		getAxisLabelStyle,
		getGridConfig,
		getCountYAxis,
		getDataZoomConfig,
		getLineSeriesStyle,
		getEmphasisConfig,
		getUniversalTransitionConfig
	} from '#lib/utils/chartTheme.js';

	// Compact layout follows the chart's own width, not the window's.
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	// Colours and link positions follow the whole corpus, never the selection.
	const corpusCountries = $derived(
		countryOrder(articleState.datasets[datasetState.selected] ?? articleState.filtered)
	);
	const aggregate = $derived(aggregateByCountryAndYear(articleState.filtered, corpusCountries));
	const headingSubtitle = $derived(`${$articleCount(aggregate.articlesAnalyzed)}`);
	const heading = useChartCardHeading(() => ({
		title: $t.charts.volumeByCountry,
		subtitle: headingSubtitle
	}));
	let options = $derived.by(() => {
		const currentT = $t; // Capture current translations for reactive updates
		const currentLang = $currentLanguage; // Capture current language for reactive updates

		const { countryYearCounts, countries, years } = aggregate;

		const series = countries.map((country) => {
			const index = corpusCountries.indexOf(country);
			const color = seriesColorPalette[index % seriesColorPalette.length];
			const lineStyle = getLineSeriesStyle(isMobile, color);
			return {
				name: country,
				type: 'line' as const,
				stack: viewOptionsState.volumeChart === 'area' ? 'total' : undefined,
				areaStyle:
					viewOptionsState.volumeChart === 'area'
						? {
								opacity: 0.4
							}
						: undefined,
				emphasis: getEmphasisConfig(),
				...getUniversalTransitionConfig(),
				id: `volume-${index}`,
				data: years.map((year) => countryYearCounts[country][year] || 0),
				color,
				...lineStyle,
				// Straight segments: a spline invents values between years that do not exist.
				smooth: false
			};
		});

		const tooltipConfig = getTooltipConfig(isMobile);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				trigger: 'axis',
				axisPointer: getAxisPointerConfig(),
				formatter: createTrendTooltipFormatter({
					getTotalLabel: () => currentT.common.total,
					lang: () => currentLang,
					sort: true
				})
			},
			legend: {
				...getLegendConfig(isMobile),
				data: countries,
				top: 0
			},
			grid: getGridConfig(isMobile, { hasLegendTop: true, hasDataZoom: true }),
			xAxis: {
				type: 'category',
				boundaryGap: false,
				data: years,
				axisLine: getAxisLineStyle(),
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					rotate: isMobile ? 45 : 0
				}
			},
			yAxis: getCountYAxis(isMobile, currentLang),
			series: series,
			dataZoom: getDataZoomConfig(isMobile)
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.charts.volumeByCountry} subtitle={headingSubtitle} />
{/if}
{#if articleState.filtered.length > 0}
	<div class="chart-toolbar">
		<ChartTypeToggle
			options={[
				{ value: 'area', label: $t.charts.stackedAreas, icon: AreaChartIcon },
				{ value: 'line', label: $t.charts.lines, icon: LineChartIcon }
			]}
			value={viewOptionsState.volumeChart}
			onChange={(value) => (viewOptionsState.volumeChart = value as 'area' | 'line')}
			ariaLabel={$t.charts.volumeByCountry}
		/>
	</div>

	<div
		style="height: {isMobile ? '400px' : '500px'}; position: relative;"
		class="chart-container"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.charts.volumeByCountry}
	>
		<Chart chartId="volume-chart" legendOrder={corpusCountries} {init} {options} />
	</div>
	<ChartDataTable
		columns={[
			{ label: $t.audit.year },
			...aggregate.countries.map((label) => ({ label, format: 'integer' as const }))
		]}
		rows={aggregate.years.map((year) => [
			year,
			...aggregate.countries.map((country) => aggregate.countryYearCounts[country][year] ?? 0)
		])}
		caption={$t.charts.volumeByCountry}
		filenamePrefix="volume"
	/>
	<PartialYearNote lastYear={aggregate.years.at(-1)} />
{:else}
	<p class="chart-empty">{$t.table.noFilteredArticles}</p>
{/if}
