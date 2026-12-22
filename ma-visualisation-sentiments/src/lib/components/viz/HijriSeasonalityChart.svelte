<!--
  HijriSeasonalityChart Component

  Coverage volume, mean centrality and mean polarity across the twelve Hijri
  months. The volume is drawn on a polar axis by default (the calendar is a
  cycle); the bar layout sets either mean under it, in a panel of its own.

  Every other temporal view in this app buckets by Gregorian year or month.
  On those axes IWAC coverage looks nearly flat across the year, because the
  Hijri year drifts ~11 days against the Gregorian one and smears any lunar
  pattern across all twelve Gregorian months over a 60-year corpus. Bucketed
  by Hijri month instead, coverage nearly doubles in Ramadan and the hajj
  months — and what gets published in them is also markedly more centred on
  Islam and rated more positively, which is why the means share the calendar.
-->
<script lang="ts">
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import Chart from './CitableChart.svelte';
	import { articleCount, dec, num } from '#lib/i18n/utils.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';

	import { articleState } from '#lib/stores/index.js';
	import { t } from '#lib/i18n/index.js';
	import { centralityScores } from '#lib/stores/derivations.js';
	import { aggregateByHijriMonth, type HijriMonthMean } from '#lib/utils/chartAggregators.js';
	import { tooltipHeader, tooltipPanel, tooltipRow } from '#lib/utils/chartFormatters.js';
	import { fittedScale } from '#lib/utils/measureDisplay.js';
	import { MEASURE_SCALES } from '#lib/utils/newspaperRanking.js';
	import { HIJRI_MONTH_KEYS } from '#lib/utils/hijri.js';
	import { isLowN, LOW_N_THRESHOLD } from '#lib/utils/stats.js';
	import DatasetBadge from '../ui/DatasetBadge.svelte';
	import ChartTypeToggle from './ChartTypeToggle.svelte';
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import {
		centralityColors,
		seriesColorPalette,
		chartColors,
		getTooltipConfig,
		getAxisLabelStyle
	} from '#lib/utils/chartTheme.js';
	import CircleIcon from '@lucide/svelte/icons/circle';
	import CrosshairIcon from '@lucide/svelte/icons/crosshair';
	import SmileIcon from '@lucide/svelte/icons/smile';
	import BarChart3Icon from '@lucide/svelte/icons/bar-chart-3';

	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	/**
	 * Polar reads the cycle; the bar chart is the accessible/precise fallback
	 * and is easier to compare month against month.
	 */

	let layoutOptions = $derived([
		{ value: 'polar', label: $t.seasonality.cycleLayout, icon: CircleIcon },
		{ value: 'bar', label: $t.charts.bars, icon: BarChart3Icon }
	]);

	let seasonality = $derived(aggregateByHijriMonth(articleState.filtered, centralityScores));

	let monthNames = $derived(HIJRI_MONTH_KEYS.map((key) => $t.seasonality.months[key]));

	/** Months carrying a major observance get a brighter fill and a legend note. */
	const OBSERVANCE_INDICES = new Set([8, 9, 11]); // Ramadan, Shawwal, Dhu al-Hijjah

	/** The mean drawn under the volume in the bar layout. */
	let measure = $derived(
		viewOptionsState.seasonalityMeasure === 'polarity'
			? {
					key: 'polarity' as const,
					label: $t.seasonality.averagePolarity,
					// From neutral outwards: the zero is the reference a mean is read against.
					scale: fittedScale(
						'polarity',
						seasonality.buckets.flatMap(({ polarity }) =>
							polarity.low === null || polarity.high === null ? [] : [polarity.low, polarity.high]
						)
					)
				}
			: {
					key: 'centrality' as const,
					label: $t.filters.averageCentrality,
					// The whole scale, so half a point is not misread as a swing.
					scale: MEASURE_SCALES.centrality
				}
	);

	let measureOptions = $derived([
		{ value: 'centrality', label: $t.filters.centrality, icon: CrosshairIcon },
		{ value: 'polarity', label: $t.filters.polarity, icon: SmileIcon }
	]);

	/** Mean and its n, as the tooltip gives them. */
	function meanText({ mean, n }: HijriMonthMean): string {
		return mean === null ? '—' : `${$dec(mean, 2)} (n = ${$num(n)})`;
	}

	// The title lives in the DOM (ChartCard's h2), not in the canvas.
	let headingTitle = $derived(`${$t.seasonality.chartTitle} (${$articleCount(seasonality.total)})`);
	const heading = useChartCardHeading(() => ({
		title: headingTitle,
		subtitle: $t.seasonality.chartSubtitle
	}));

	let options = $derived.by(() => {
		const currentT = $t;
		const { buckets } = seasonality;
		const names = monthNames;

		const barColor = (i: number) =>
			OBSERVANCE_INDICES.has(i) ? centralityColors['Très central'] : centralityColors['Secondaire'];

		const volumeData = buckets.map((bucket, i) => ({
			value: bucket.count,
			itemStyle: { color: barColor(i) }
		}));

		const means = buckets.map((bucket) => bucket[measure.key]);
		// A month whose mean rests on few rated articles is drawn as a hollow,
		// faded point: still there, visibly weaker. Only the mean is affected —
		// the bar is a count, and a small count is exact.
		const datum = ({ mean, n }: HijriMonthMean) =>
			mean === null || !isLowN(n)
				? mean
				: { value: mean, symbol: 'emptyCircle', itemStyle: { opacity: 0.45 } };

		const tooltipConfig = getTooltipConfig(isMobile);

		const tooltipFormatter = (params: unknown) => {
			const list = Array.isArray(params) ? params : [params];
			const first = list[0] as { dataIndex?: number };
			const i = first?.dataIndex ?? 0;
			const bucket = buckets[i];
			if (!bucket) return '';

			return tooltipPanel(
				240,
				tooltipHeader(names[i]),
				tooltipRow(currentT.common.articles, $num(bucket.count)),
				tooltipRow(currentT.seasonality.coverageIndex, `${$dec(bucket.index, 2)}×`),
				tooltipRow(currentT.filters.averageCentrality, meanText(bucket.centrality)),
				tooltipRow(currentT.seasonality.averagePolarity, meanText(bucket.polarity))
			);
		};

		if (viewOptionsState.seasonalityChart === 'polar') {
			return {
				backgroundColor: 'transparent',
				tooltip: { ...tooltipConfig, trigger: 'item', formatter: tooltipFormatter },
				polar: { radius: isMobile ? ['18%', '66%'] : ['20%', '72%'], center: ['50%', '50%'] },
				angleAxis: {
					type: 'category',
					data: names,
					startAngle: 90,
					// Calendars run clockwise; ECharts defaults to counter-clockwise.
					clockwise: true,
					axisLabel: {
						...getAxisLabelStyle(isMobile),
						fontSize: 11
					},
					axisLine: { lineStyle: { color: chartColors.border.subtle } },
					axisTick: { show: false }
				},
				radiusAxis: {
					// Radial tick labels sit right where the month names do and collide
					// with them. The rings still convey relative magnitude, the tooltip
					// gives exact counts, and the bar chart is one click away for
					// precise reading — so drop the labels rather than the readability.
					axisLabel: { show: false },
					axisLine: { show: false },
					splitLine: { lineStyle: { color: chartColors.border.subtle } }
				},
				series: [
					{
						name: currentT.common.articles,
						type: 'bar',
						coordinateSystem: 'polar',
						data: volumeData,
						itemStyle: { borderRadius: 0 }
					}
				]
			} as EChartsOption;
		}

		const x = {
			type: 'category',
			data: names,
			axisLine: { lineStyle: { color: chartColors.border.subtle } },
			axisTick: { alignWithLabel: true, lineStyle: { color: chartColors.axis.tickLine } }
		};
		const nameTextStyle = {
			color: chartColors.text.secondary,
			fontSize: 11,
			fontFamily: '"JetBrains Mono", ui-monospace, monospace',
			align: 'left'
		};
		const { scale, label } = measure;

		// Two panels over one calendar, not two scales on one: a count and a mean
		// share no unit, so where a bar met the line meant nothing.
		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				trigger: 'axis',
				axisPointer: {
					type: 'shadow',
					shadowStyle: { color: chartColors.axis.pointerShadowNeutral }
				},
				formatter: tooltipFormatter
			},
			axisPointer: { link: [{ xAxisIndex: 'all' }] },
			// Explicit margins, not containLabel: each panel would otherwise size its
			// own label gutter and the months would no longer line up.
			grid: [
				{ top: 28, height: isMobile ? 150 : 210, left: 52, right: 12 },
				{ top: isMobile ? 226 : 288, bottom: isMobile ? 84 : 64, left: 52, right: 12 }
			],
			xAxis: [
				{ ...x, gridIndex: 0, axisLabel: { show: false } },
				{
					...x,
					gridIndex: 1,
					// The month names stay under the lower panel however far below zero
					// its polarity scale runs.
					axisLine: { ...x.axisLine, onZero: false },
					axisLabel: {
						...getAxisLabelStyle(isMobile),
						interval: 0,
						rotate: isMobile ? 60 : 30
					}
				}
			],
			yAxis: [
				{
					type: 'value',
					gridIndex: 0,
					name: currentT.common.articles,
					nameTextStyle,
					axisLabel: {
						...getAxisLabelStyle(isMobile),
						formatter: (value: number) => $num(value)
					},
					splitLine: { lineStyle: { color: chartColors.border.subtle } }
				},
				{
					type: 'value',
					gridIndex: 1,
					name: label,
					min: scale.min,
					max: scale.max,
					interval: (scale.max - scale.min) / 4,
					nameTextStyle,
					axisLabel: {
						...getAxisLabelStyle(isMobile),
						formatter: (value: number) => $num(value)
					},
					splitLine: { lineStyle: { color: chartColors.border.subtle } }
				}
			],
			series: [
				{
					name: currentT.common.articles,
					type: 'bar',
					xAxisIndex: 0,
					yAxisIndex: 0,
					data: volumeData,
					barCategoryGap: '30%',
					itemStyle: { borderRadius: 0 }
				},
				{
					name: currentT.ranking.confidenceInterval,
					type: 'custom',
					xAxisIndex: 1,
					yAxisIndex: 1,
					silent: true,
					data: means.map((entry, i) => [i, entry.mean ?? NaN]),
					renderItem: (
						params: { dataIndex: number },
						api: { coord: (point: [number, number]) => [number, number] }
					) => {
						const { low, high } = means[params.dataIndex];
						if (low === null || high === null) return { type: 'group', children: [] };
						const [cx, y1] = api.coord([params.dataIndex, low]);
						const [, y2] = api.coord([params.dataIndex, high]);
						return {
							type: 'line',
							shape: { x1: cx, x2: cx, y1, y2 },
							style: { stroke: chartColors.text.muted, lineWidth: 1.5 }
						};
					},
					z: 1
				},
				{
					name: label,
					type: 'line',
					xAxisIndex: 1,
					yAxisIndex: 1,
					data: means.map(datum),
					connectNulls: false,
					smooth: false,
					// Filled: the line series' own default is the hollow circle, which here
					// means a month with few rated articles.
					symbol: 'circle',
					symbolSize: 8,
					color: seriesColorPalette[0],
					lineStyle: { width: 2 },
					z: 2
				}
			]
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={headingTitle} subtitle={$t.seasonality.chartSubtitle} />
{/if}
{#if articleState.filtered.length > 0}
	<div class="chart-toolbar">
		<DatasetBadge size="sm" />
		<div class="flex flex-wrap justify-center gap-2">
			<ChartTypeToggle
				options={layoutOptions}
				value={viewOptionsState.seasonalityChart}
				onChange={(value) => (viewOptionsState.seasonalityChart = value as 'polar' | 'bar')}
				ariaLabel={$t.seasonality.chartTitle}
			/>
			<!-- The cycle draws the volume alone; both means are in its tooltip. -->
			{#if viewOptionsState.seasonalityChart === 'bar'}
				<ChartTypeToggle
					options={measureOptions}
					value={viewOptionsState.seasonalityMeasure}
					onChange={(value) =>
						(viewOptionsState.seasonalityMeasure = value as 'centrality' | 'polarity')}
					ariaLabel={$t.seasonality.measure}
				/>
			{/if}
		</div>
	</div>

	<div
		bind:clientWidth={containerWidth}
		style="height: {isMobile ? '460px' : '560px'}; position: relative;"
		class="chart-container"
		role="img"
		aria-label={$t.seasonality.chartTitle}
	>
		{#key viewOptionsState.seasonalityChart}
			<!-- ECharts merges successive setOption calls, so switching layouts
			     would otherwise leave the polar coordinate system behind and render
			     the cycle on top of the bars. Keying rebuilds the instance. -->
			<Chart chartId="hijri-seasonality-chart" {init} {options} />
		{/key}
	</div>

	<ChartDataTable
		columns={[
			{ label: $t.chartData.month },
			{ label: $t.chartData.articles, format: 'integer' },
			{ label: $t.chartData.coverageIndex, format: 'decimal', digits: 2 },
			{ label: $t.chartData.meanCentrality, format: 'decimal', digits: 2 },
			{ label: $t.seasonality.ratedArticles, format: 'integer' },
			{ label: $t.seasonality.averagePolarity, format: 'decimal', digits: 2 },
			{ label: $t.seasonality.ratedPolarity, format: 'integer' }
		]}
		rows={seasonality.buckets.map((bucket, i) => [
			monthNames[i],
			bucket.count,
			bucket.index,
			bucket.centrality.mean,
			bucket.centrality.n,
			bucket.polarity.mean,
			bucket.polarity.n
		])}
		filenamePrefix="iwac-hijri-seasonality"
		caption={$t.chartData.seasonalityCaption}
	/>

	<p class="calendar-note">
		{$t.seasonality.ordinalNote.replace('{min}', $num(LOW_N_THRESHOLD))}
	</p>
	<p class="calendar-note">{$t.seasonality.calendarNote}</p>

	{#if seasonality.undated > 0}
		<p class="calendar-note">
			{$t.seasonality.undatedNote.replace('{count}', $num(seasonality.undated))}
		</p>
	{/if}
{:else}
	<p class="chart-empty">{$t.table.noFilteredArticles}</p>
{/if}

<style>
	/* Methodological footnote — the calendar caveat belongs next to the
	   chart, not buried in a tooltip (see .impeccable.md principle 3). */
	.calendar-note {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		line-height: var(--line-height-relaxed);
		color: var(--text-muted);
		max-width: var(--prose-width);
		margin: var(--space-3) auto 0;
		padding-top: var(--space-3);
		border-top: 1px dashed var(--border-subtle);
	}
</style>
