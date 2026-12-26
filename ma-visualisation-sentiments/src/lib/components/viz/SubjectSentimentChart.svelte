<!--
  SubjectSentimentChart Component

  The articles catalogued under each subject, by mean rating: the selected
  model's dot and 95% interval, with every other model's mean over the same
  articles as a small tick. The ticks carry one colour, not one per model:
  what they show is how far the reading depends on the model, and the tooltip
  and the table name each of them.

  Every subject above the minimum is in the data table. The chart shows the two
  ends of the scale by default, because ninety rows of overlapping intervals
  hide the only thing they can say.
-->
<script lang="ts">
	import type { EChartsOption } from 'echarts';
	import { articleState, datasetState } from '#lib/stores/index.js';
	import { keywordState, retryKeywords } from '#lib/stores/keywords.svelte.js';
	import { VIEW_OPTIONS, viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
	import { t } from '#lib/i18n/index.js';
	import { dec, num, pct } from '#lib/i18n/utils.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import { tooltipHeader, tooltipPanel, tooltipRow } from '#lib/utils/chartFormatters.js';
	import {
		chartColors,
		getAxisLabelStyle,
		getHorizontalTicks,
		getLegendConfig,
		getTooltipConfig
	} from '#lib/utils/chartTheme.js';
	import {
		intervalChartHeight,
		intervalDotSize,
		intervalGrid,
		intervalRowAxis,
		intervalWhiskers,
		twinValueAxes
	} from '#lib/utils/intervalChart.js';
	import { fittedScale, measureColor, neutralPoint } from '#lib/utils/measureDisplay.js';
	import { datasetReadiness } from '#lib/utils/datasetReadiness.js';
	import { isProportionMeasure } from '#lib/utils/newspaperRanking.js';
	import { LOW_N_THRESHOLD } from '#lib/utils/stats.js';
	import { shortSubjectList, subjectSentiment } from '#lib/utils/subjectSentiment.js';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import DatasetLoadError from '../common/DatasetLoadError.svelte';
	import LoadingState from '../common/LoadingState.svelte';
	import ResourceLoadError from '../common/ResourceLoadError.svelte';
	import DatasetBadge from '../ui/DatasetBadge.svelte';
	import Chart from './CitableChart.svelte';
	import ChartHeading from './ChartHeading.svelte';
	import MeasureToggle from './MeasureToggle.svelte';

	/** Rows of the short chart: half from each end when ordered by mean. */
	const SHORT = 30;

	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	const measure = $derived(viewOptionsState.subjectMeasure);
	const order = $derived(viewOptionsState.subjectOrder);
	const minArticles = $derived(viewOptionsState.subjectMinCount);
	const isShare = $derived(isProportionMeasure(measure));
	const valueFormat = $derived(
		isShare ? { format: 'percent' as const, digits: 1 } : { format: 'decimal' as const, digits: 2 }
	);
	const show = (value: number) => (isShare ? $pct(value, 1) : $dec(value, 2));

	const models = $derived(
		datasetIdsOf(datasetState.generation).map((id) => ({
			id,
			name: datasetState.getById(id)?.name ?? id
		}))
	);
	const readiness = $derived(
		datasetReadiness(
			models.map((model) => model.id),
			articleState.loadStates
		)
	);
	const selectedName = $derived(
		models.find((model) => model.id === datasetState.selected)?.name ?? datasetState.selected
	);

	const result = $derived(
		keywordState.payload
			? subjectSentiment({
					articles: articleState.filtered,
					panel: models.map(({ id }) => articleState.datasets[id]),
					keywords: keywordState.payload,
					measure,
					minArticles,
					order
				})
			: null
	);
	const allRows = $derived(result?.rows ?? []);
	const rows = $derived(
		viewOptionsState.subjectRows === 'all' ? allRows : shortSubjectList(allRows, order, SHORT)
	);

	const measureLabel = $derived(
		{
			polarity: $t.ranking.meanPolarity,
			subjectivity: $t.ranking.meanSubjectivity,
			centrality: $t.ranking.meanCentrality,
			positive: $t.ranking.positiveShare,
			negative: $t.ranking.negativeShare,
			net: $t.ranking.netShare
		}[measure]
	);
	const headingTitle = $derived(`${$t.subjects.chartTitle} — ${measureLabel}`);
	const headingSubtitle = $derived(
		$t.subjects.chartSubtitle
			.replace('{min}', $num(minArticles))
			.replace('{shown}', $num(rows.length))
			.replace('{total}', $num(allRows.length))
	);
	const heading = useChartCardHeading(() => ({ title: headingTitle, subtitle: headingSubtitle }));

	function setMinimum(event: Event) {
		const input = event.currentTarget as HTMLInputElement;
		const parsed = VIEW_OPTIONS.subjectMinCount.parse(input.value);
		if (parsed !== undefined) viewOptionsState.subjectMinCount = parsed;
		else input.value = String(viewOptionsState.subjectMinCount);
	}

	const options = $derived.by(() => {
		const currentT = $t;
		const scale = fittedScale(
			measure,
			rows.flatMap(({ selected, panel }) => [
				selected.low,
				selected.high,
				...panel.flatMap((summary) => (summary ? [summary.mean] : []))
			])
		);
		const neutral = neutralPoint(measure);
		const intervals = rows.map(({ subject, selected }) => ({
			label: subject,
			value: selected.mean,
			low: selected.low,
			high: selected.high
		}));
		// The short list by mean is two ends of the scale: an empty row marks where
		// the subjects between them were left out.
		if (order === 'mean' && rows.length < allRows.length)
			intervals.splice(SHORT / 2, 0, { label: '⋯', value: NaN, low: 0, high: 0 });
		const others = rows.flatMap((row) =>
			row.panel.flatMap((summary, index) =>
				summary && models[index].id !== datasetState.selected
					? [{ value: [summary.mean, row.subject], model: index }]
					: []
			)
		);
		const byName = new Map(rows.map((row) => [row.subject, row]));
		const tick = (value: number) => (isShare ? $pct(value, 0) : $num(value));
		const axisLabel = getAxisLabelStyle(isMobile);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...getTooltipConfig(isMobile),
				trigger: 'item',
				formatter: (params: unknown) => {
					const row = byName.get((params as { value?: [number, string] }).value?.[1] ?? '');
					if (!row) return '';
					return tooltipPanel(
						250,
						tooltipHeader(row.subject),
						tooltipRow(selectedName, show(row.selected.mean)),
						tooltipRow(
							currentT.ranking.confidenceInterval,
							`${show(row.selected.low)} – ${show(row.selected.high)}`
						),
						tooltipRow(currentT.common.articles, $num(row.selected.n)),
						...models.flatMap((model, index) =>
							model.id === datasetState.selected
								? []
								: [tooltipRow(model.name, row.panel[index] ? show(row.panel[index].mean) : '—')]
						),
						tooltipRow(currentT.subjects.spread, row.spread === null ? '—' : show(row.spread))
					);
				}
			},
			legend: {
				...getLegendConfig(isMobile),
				data: [
					{ name: selectedName, icon: 'circle', itemStyle: { color: chartColors.text.secondary } },
					{ name: currentT.subjects.otherModels, icon: 'path://M0,0L2,0L2,12L0,12Z' }
				],
				selectedMode: false,
				top: 0
			},
			grid: { ...intervalGrid(isMobile), top: isMobile ? 72 : 64 },
			xAxis: twinValueAxes(
				{
					min: scale.min,
					max: scale.max,
					...getHorizontalTicks(isMobile),
					axisLabel: { ...axisLabel, formatter: tick }
				},
				{
					top: {
						axisLabel: {
							...axisLabel,
							formatter: (value: number) =>
								value === neutral ? `${currentT.ranking.neutralLine}\n${tick(value)}` : tick(value)
						}
					}
				}
			),
			yAxis: intervalRowAxis(intervals, isMobile),
			series: [
				intervalWhiskers(intervals, currentT.ranking.confidenceInterval),
				{
					name: currentT.subjects.otherModels,
					type: 'scatter',
					symbol: 'rect',
					symbolSize: [2, 12],
					itemStyle: { color: chartColors.text.muted },
					data: others,
					z: 2
				},
				{
					name: selectedName,
					type: 'scatter',
					symbolSize: intervalDotSize(isMobile),
					data: rows.map(({ subject, selected }) => ({
						value: [selected.mean, subject],
						itemStyle: {
							color: measureColor(measure, selected.mean),
							borderColor: chartColors.background.dark,
							borderWidth: 1
						}
					})),
					markLine: {
						silent: true,
						symbol: 'none',
						lineStyle: { color: chartColors.text.subtle, type: 'dashed', width: 1 },
						label: { show: false },
						data: neutral === null ? [] : [{ xAxis: neutral }]
					},
					z: 3
				}
			]
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={headingTitle} subtitle={headingSubtitle} />
{/if}
<div class="chart-toolbar">
	<DatasetBadge size="sm" />
	<MeasureToggle
		value={measure}
		onChange={(value) => (viewOptionsState.subjectMeasure = value)}
		ariaLabel={$t.subjects.chartTitle}
	/>
</div>
<div class="subject-controls">
	<label>
		<span>{$t.subjects.order}</span>
		<select class="select-sm" bind:value={viewOptionsState.subjectOrder}>
			<option value="mean">{$t.subjects.orderMean}</option>
			<option value="spread">{$t.subjects.orderSpread}</option>
			<option value="count">{$t.subjects.orderCount}</option>
		</select>
	</label>
	<label>
		<span>{$t.subjects.rows}</span>
		<select class="select-sm" bind:value={viewOptionsState.subjectRows}>
			<option value="30">
				{(order === 'mean' ? $t.subjects.rowsShort : $t.subjects.rowsTop).replaceAll(
					'{count}',
					$num(order === 'mean' ? SHORT / 2 : SHORT)
				)}
			</option>
			<option value="all">{$t.subjects.rowsAll}</option>
		</select>
	</label>
	<label>
		<span>{$t.subjects.minimum}</span>
		<input type="number" min="30" max="5000" step="10" value={minArticles} onchange={setMinimum} />
	</label>
</div>

{#if readiness.failed.length > 0}
	<DatasetLoadError ids={readiness.failed} />
{/if}

{#if keywordState.loadState.status === 'error'}
	<ResourceLoadError error={keywordState.loadState.error} onRetry={() => retryKeywords(fetch)} />
{:else if !result}
	<LoadingState />
{:else if rows.length > 0}
	<div
		style="height: {intervalChartHeight(rows.length, isMobile) + 40}px; position: relative;"
		class="chart-container"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={headingTitle}
	>
		<Chart chartId="subject-sentiment-chart" {init} {options} />
	</div>

	<ChartDataTable
		columns={[
			{ label: $t.subjects.subject },
			{ label: $t.chartData.articles, format: 'integer' },
			{ label: $t.chartData.mean, ...valueFormat },
			{ label: $t.chartData.ciLow, ...valueFormat },
			{ label: $t.chartData.ciHigh, ...valueFormat },
			...models.map((model) => ({ label: model.name, ...valueFormat })),
			{ label: $t.subjects.spread, ...valueFormat }
		]}
		rows={[...allRows]
			.reverse()
			.map(({ subject, selected, panel, spread }) => [
				subject,
				selected.n,
				selected.mean,
				selected.low,
				selected.high,
				...panel.map((summary) => summary?.mean ?? null),
				spread
			])}
		filenamePrefix="iwac-subject-sentiment"
		caption={`${$t.subjects.caption} — ${measureLabel}`}
	/>

	<p class="chart-note">{$t.subjects.readingNote}</p>
	<p class="chart-note">{$t.subjects.panelNote.replace('{min}', $num(LOW_N_THRESHOLD))}</p>
	{#if result.excluded > 0}
		<p class="chart-note">
			{$t.subjects.excludedNote
				.replace('{count}', $num(result.excluded))
				.replace('{min}', $num(minArticles))}
		</p>
	{/if}
{:else}
	<p class="chart-empty">
		{$t.subjects.noneAboveThreshold.replace('{min}', $num(minArticles))}
	</p>
{/if}

<style>
	.subject-controls {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-3) var(--space-5);
		margin-bottom: var(--space-4);
	}

	.subject-controls label {
		display: flex;
		align-items: center;
		gap: var(--gap-inline);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
	}

	.subject-controls input {
		width: 9ch;
		padding: var(--space-1) var(--space-2);
		border: 1px solid var(--border-default);
		border-radius: var(--radius-panel);
		background: var(--surface-nested);
		color: var(--text-primary);
	}
</style>
