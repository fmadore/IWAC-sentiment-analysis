<!--
  NewspaperDisagreementChart Component

  Newspapers ranked by how far apart the generation's models are, with 95% CIs.

  Deliberately the mirror image of NewspaperRankingChart: same dot plot, same
  30-article threshold, same interval treatment, same "n titles omitted" note —
  but the axis is cross-model spread instead of mean sentiment. Reading the two
  side by side is the point, because a title can be unremarkable in what it says
  and an outlier in how much the models argue about it.

  It cannot live in the ranking view, tempting as that is. That view carries the
  shared filter rail, so the polarity/subjectivity/centrality facets would select
  articles BY the label being measured and every number here would be circular.
  The agreement view is self-contained and already enforces the corpus-facets-only
  rule; that is why this sits here.
-->
<script lang="ts">
	import Chart from './CitableChart.svelte';
	import { dec, num, pct } from '#lib/i18n/utils.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';

	import { t } from '#lib/i18n/index.js';
	import {
		countExcludedTitles,
		dimensionScale,
		type AgreementDimension,
		type ConsensusRow,
		type NewspaperDisagreement
	} from '#lib/utils/consensus.js';
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import { tooltipHeader, tooltipPanel, tooltipRow } from '#lib/utils/chartFormatters.js';
	import {
		chartColors,
		CHART_FONT_FLOOR,
		getTooltipConfig,
		getAxisLabelStyle,
		getHorizontalTicks
	} from '#lib/utils/chartTheme.js';
	import {
		intervalChartHeight,
		intervalDotSize,
		intervalGrid,
		intervalRowAxis,
		intervalWhiskers,
		twinValueAxes
	} from '#lib/utils/intervalChart.js';

	interface NewspaperDisagreementChartProps {
		rows: ConsensusRow[];
		/** Ranked once by ConsensusSection, which mounts the three charts reading it. */
		ranks: NewspaperDisagreement[];
		dimension: AgreementDimension;
		includeDeclined: boolean;
		minArticles?: number;
	}

	let {
		rows,
		ranks,
		dimension,
		includeDeclined,
		minArticles = 30
	}: NewspaperDisagreementChartProps = $props();

	// Compact layout follows the chart's own width, not the window's.
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	let excluded = $derived(countExcludedTitles(rows, dimension, { includeDeclined, minArticles }));

	// The axis runs the full width the scale allows, not the width the data
	// happens to reach: a corpus where nobody disagrees much should look like one.
	let maxSpread = $derived.by(() => {
		const { ordinals } = dimensionScale(dimension, includeDeclined);
		return Math.max(...ordinals) - Math.min(...ordinals);
	});

	const headingSubtitle = $derived(
		$t.agreement.disagreementSubtitle.replace('{min}', String(minArticles))
	);
	const heading = useChartCardHeading(() => ({
		title: $t.agreement.disagreementTitle,
		subtitle: headingSubtitle
	}));

	let options = $derived.by(() => {
		const currentT = $t;
		const intervals = ranks.map((rank) => ({
			label: rank.newspaper,
			value: rank.mean,
			low: rank.mean - rank.confidence,
			high: rank.mean + rank.confidence
		}));
		const tooltipConfig = getTooltipConfig(isMobile);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				trigger: 'item',
				formatter: (params: unknown) => {
					const rank = ranks[(params as { dataIndex?: number }).dataIndex ?? 0];
					if (!rank) return '';

					const low = $dec(rank.mean - rank.confidence, 2);
					const high = $dec(rank.mean + rank.confidence, 2);

					return tooltipPanel(
						250,
						tooltipHeader(rank.newspaper),
						tooltipRow(currentT.agreement.spread, $dec(rank.mean, 3)),
						tooltipRow(currentT.ranking.confidenceInterval, `${low} – ${high}`),
						tooltipRow(currentT.agreement.unanimityRate, $pct(rank.unanimity, 1)),
						tooltipRow(currentT.agreement.declinedShare, $pct(rank.declinedShare, 1)),
						tooltipRow(
							currentT.agreement.medianYear,
							rank.medianYear === null ? '—' : String(rank.medianYear)
						),
						tooltipRow(currentT.common.articles, $num(rank.n))
					);
				}
			},
			grid: intervalGrid(isMobile),
			xAxis: twinValueAxes(
				{
					min: 0,
					max: maxSpread,
					...getHorizontalTicks(isMobile),
					axisLabel: { ...getAxisLabelStyle(isMobile), formatter: (value: number) => $num(value) }
				},
				{
					bottom: {
						name: isMobile ? undefined : currentT.agreement.disagreementAxis,
						nameLocation: 'middle',
						nameGap: 30,
						nameTextStyle: {
							color: chartColors.text.secondary,
							fontSize: CHART_FONT_FLOOR,
							fontFamily: '"JetBrains Mono", ui-monospace, monospace'
						}
					}
				}
			),
			yAxis: intervalRowAxis(intervals, isMobile),
			series: [
				intervalWhiskers(intervals, currentT.ranking.confidenceInterval),
				{
					name: currentT.agreement.spread,
					type: 'scatter',
					symbolSize: intervalDotSize(isMobile),
					// One colour throughout: spread has no pole and no midpoint, so a
					// diverging ramp would imply a direction the measure does not have.
					itemStyle: { color: chartColors.chrome.accent },
					data: ranks.map((rank) => [rank.mean, rank.newspaper]),
					z: 2
				}
			]
		} as EChartsOption;
	});

	let chartHeight = $derived(intervalChartHeight(ranks.length, isMobile));
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.agreement.disagreementTitle} subtitle={headingSubtitle} />
{/if}
{#if ranks.length > 0}
	<div
		style="height: {chartHeight}px; position: relative;"
		class="chart-container"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.agreement.disagreementTitle}
	>
		<Chart chartId="newspaper-disagreement-chart" {init} {options} />
	</div>

	<ChartDataTable
		columns={[
			{ label: $t.chartData.newspaper },
			{ label: $t.chartData.spread, format: 'decimal', digits: 3 },
			{ label: $t.chartData.ciLow, format: 'decimal', digits: 3 },
			{ label: $t.chartData.ciHigh, format: 'decimal', digits: 3 },
			{ label: $t.chartData.unanimity, format: 'percent', digits: 1 },
			{ label: $t.chartData.declined, format: 'percent', digits: 1 },
			{ label: $t.chartData.medianYear },
			{ label: $t.chartData.articles, format: 'integer' }
		]}
		rows={[...ranks]
			.reverse()
			.map((rank) => [
				rank.newspaper,
				rank.mean,
				rank.mean - rank.confidence,
				rank.mean + rank.confidence,
				rank.unanimity,
				rank.declinedShare,
				rank.medianYear,
				rank.n
			])}
		filenamePrefix="iwac-newspaper-disagreement"
		caption={$t.chartData.disagreementCaption}
	/>

	<p class="chart-note">{$t.agreement.disagreementNote}</p>

	{#if excluded > 0}
		<p class="chart-note">
			{$t.agreement.disagreementExcluded
				.replace('{count}', String(excluded))
				.replace('{min}', String(minArticles))}
		</p>
	{/if}
{:else}
	<p class="chart-empty">
		{$t.agreement.disagreementEmpty.replace('{min}', String(minArticles))}
	</p>
{/if}
