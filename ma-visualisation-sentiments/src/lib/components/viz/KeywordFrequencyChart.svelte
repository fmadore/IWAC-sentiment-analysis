<script lang="ts">
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import Chart from './CitableChart.svelte';
	import ChartHeading from './ChartHeading.svelte';
	import { num, dec, pct, shareDigits } from '#lib/i18n/utils.js';
	import { extremeState, retryCurrentExtremeAnalysis } from '#lib/stores/index.js';
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import ResourceLoadError from '#lib/components/common/ResourceLoadError.svelte';
	import { t } from '#lib/i18n/index.js';
	import Spinner from '#lib/components/common/Spinner.svelte';
	import type { ExtremeCategory, KeywordType } from '#lib/types/extremeAnalysis.js';
	import {
		getExtremeCategoryConfig,
		getTopKeywords,
		getDistinctiveKeywords,
		OPPOSITE_CATEGORY
	} from '#lib/utils/extremeAnalysis.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import {
		getTooltipConfig,
		getAxisLineStyle,
		getAxisLabelStyle,
		getHorizontalTicks,
		getSplitLineStyle,
		chartColors
	} from '#lib/utils/chartTheme.js';

	// ECharts imports
	import { init } from '#lib/utils/echartsSetup.js';
	import { tooltipHeader, tooltipPanel, tooltipRow } from '#lib/utils/chartFormatters.js';
	import type { EChartsOption } from 'echarts';

	// Component props
	interface Props {
		selectedCategory: ExtremeCategory;
		selectedKeywordType: KeywordType;
		showTopN: number;
	}

	let { selectedCategory, selectedKeywordType, showTopN }: Props = $props();

	// Measured on the chart's own container (it sits beside the filter rail).
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	// A failed load is its own state with a Retry action; only idle and loading spin.
	let loadState = $derived(extremeState.loadState);
	let isLoading = $derived(loadState.status === 'idle' || loadState.status === 'loading');

	let ranking = $derived(viewOptionsState.keywordRanking);
	let distinctive = $derived(ranking === 'distinctive');

	/** Category names, spelled out so every catalogue key is read literally. */
	let categoryLabels = $derived<Record<ExtremeCategory, string>>({
		subjectivity_extreme_high: $t.extremeAnalysis.categories.subjectivityHigh,
		subjectivity_extreme_low: $t.extremeAnalysis.categories.subjectivityLow,
		polarity_very_negative: $t.extremeAnalysis.categories.polarityNegative,
		polarity_very_positive: $t.extremeAnalysis.categories.polarityPositive,
		centrality_very_central: $t.extremeAnalysis.categories.centralityHigh,
		centrality_not_central: $t.extremeAnalysis.categories.centralityLow
	});
	const categoryLabel = (category: ExtremeCategory) => categoryLabels[category];

	/** What each category gathers, spelled out for the same reason. */
	let descriptions = $derived<Record<ExtremeCategory, string>>({
		subjectivity_extreme_high: $t.extremeAnalysis.descriptions.subjectivityHigh,
		subjectivity_extreme_low: $t.extremeAnalysis.descriptions.subjectivityLow,
		polarity_very_negative: $t.extremeAnalysis.descriptions.polarityNegative,
		polarity_very_positive: $t.extremeAnalysis.descriptions.polarityPositive,
		centrality_very_central: $t.extremeAnalysis.descriptions.centralityHigh,
		centrality_not_central: $t.extremeAnalysis.descriptions.centralityLow
	});

	// Derived data
	let categoryData = $derived(extremeState.filtered?.analysis[selectedCategory] ?? null);
	let oppositeCategory = $derived(OPPOSITE_CATEGORY[selectedCategory]);
	let oppositeData = $derived(extremeState.filtered?.analysis[oppositeCategory] ?? null);

	/**
	 * Category size and its share of the selected corpus: the whole corpus, or
	 * every article from the filtered countries (`filteredCorpusSize`), so the
	 * share answers the same question with and without a filter.
	 */
	let categorySize = $derived(categoryData?.articles.length ?? 0);
	let corpusSize = $derived(extremeState.filtered?.statistics.total_articles ?? 0);
	let categoryShare = $derived(corpusSize > 0 ? categorySize / corpusSize : 0);

	function keywordsOf(data: typeof categoryData): Record<string, number> {
		if (!data) return {};
		return selectedKeywordType === 'subject' ? data.subject : data.spatial;
	}

	type Row = { keyword: string; count: number; contrastCount?: number; score?: number };
	const rows = $derived.by<Row[]>(() => {
		if (!categoryData) return [];
		if (distinctive && oppositeData) {
			return getDistinctiveKeywords(keywordsOf(categoryData), keywordsOf(oppositeData), showTopN);
		}
		return getTopKeywords(keywordsOf(categoryData), showTopN);
	});

	let chartTitle = $derived(
		distinctive ? $t.extremeAnalysis.distinctiveKeywords : $t.extremeAnalysis.topKeywords
	);
	let chartSubtitle = $derived(
		$t.extremeAnalysis.categorySize
			.replace('{category}', categoryLabel(selectedCategory))
			.replace('{count}', $num(categorySize))
			.replace('{share}', $pct(categoryShare, shareDigits(categoryShare)))
			.replace('{total}', $num(corpusSize))
	);
	const heading = useChartCardHeading(() => ({ title: chartTitle, subtitle: chartSubtitle }));

	// Chart options
	let options = $derived.by(() => {
		const data = categoryData;
		if (!data) return null;

		const categoryConfig = getExtremeCategoryConfig(selectedCategory);

		// Reverse for horizontal display (highest at top)
		const reversedData = [...rows].reverse();

		// Size the label column from the longest keyword rather than a large
		// percentage; containLabel already widens the grid to fit it.
		const longestLabelLength = reversedData.reduce((max, k) => Math.max(max, k.keyword.length), 0);
		const avgCharWidth = isMobile ? 6 : 7;
		const labelWidth = Math.min(
			Math.max(longestLabelLength * avgCharWidth, isMobile ? 90 : 140),
			isMobile ? 180 : 260
		);

		const tooltipConfig = getTooltipConfig(isMobile);
		const opposite = categoryLabel(oppositeCategory);
		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				trigger: 'axis',
				axisPointer: {
					type: 'shadow',
					shadowStyle: { color: chartColors.axis.pointerShadowNeutral }
				},
				formatter: (params: unknown) => {
					const point = (Array.isArray(params) ? params[0] : params) as { dataIndex: number };
					const row = reversedData[point.dataIndex];
					if (!row) return '';
					const lines = [tooltipRow($t.extremeAnalysis.articleCount, $num(row.count))];
					if (row.score !== undefined) {
						lines.push(
							tooltipRow(
								$t.extremeAnalysis.oppositeCount.replace('{category}', opposite),
								$num(row.contrastCount ?? 0)
							),
							tooltipRow($t.extremeAnalysis.distinctiveScore, $dec(row.score, 1))
						);
					}
					return tooltipPanel(160, tooltipHeader(row.keyword), ...lines);
				}
			},
			grid: {
				left: isMobile ? 8 : 12,
				right: isMobile ? '8%' : '10%',
				top: 16,
				bottom: 40,
				containLabel: true
			},
			xAxis: {
				type: 'value',
				name: distinctive ? $t.extremeAnalysis.distinctiveScore : $t.extremeAnalysis.articleCount,
				nameLocation: 'middle',
				nameGap: 28,
				nameTextStyle: { color: chartColors.text.muted },
				...getHorizontalTicks(isMobile),
				axisLabel: { ...getAxisLabelStyle(isMobile), formatter: (value: number) => $num(value) },
				axisLine: getAxisLineStyle(),
				splitLine: getSplitLineStyle()
			},
			yAxis: {
				type: 'category',
				data: reversedData.map((item) => item.keyword),
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					color: chartColors.text.secondary,
					interval: 0,
					formatter: (value: string) => {
						const maxChars = Math.floor(labelWidth / avgCharWidth);
						return value.length > maxChars
							? value.slice(0, Math.max(0, maxChars - 2)) + '…'
							: value;
					},
					margin: 12,
					overflow: 'truncate',
					width: labelWidth
				},
				axisLine: getAxisLineStyle(),
				axisTick: { show: false },
				splitLine: { show: false }
			},
			series: [
				{
					type: 'bar',
					barWidth: isMobile ? '50%' : '60%',
					data: reversedData.map((item) => ({
						value: distinctive ? Number((item.score ?? 0).toFixed(2)) : item.count,
						itemStyle: {
							color: categoryConfig?.color || chartColors.chrome.accent,
							borderRadius: 0
						}
					})),
					emphasis: {
						focus: 'series' as const,
						itemStyle: { borderColor: chartColors.text.primary, borderWidth: 1 }
					},
					animationDuration: 1000,
					animationEasing: 'cubicOut',
					animationDelay: (idx: number) => idx * 30
				}
			]
		} as EChartsOption;
	});

	let oppositeLabel = $derived(categoryLabel(oppositeCategory));
</script>

{#if !heading.inCard}
	<ChartHeading title={chartTitle} subtitle={chartSubtitle} />
{/if}
{#if loadState.status === 'error'}
	<ResourceLoadError error={loadState.error} onRetry={() => retryCurrentExtremeAnalysis(fetch)} />
{:else if isLoading}
	<!-- Loading State -->
	<div class="loading-container">
		<div class="chart-container extreme-chart-container p-4" style="min-height: 500px;">
			<div class="flex items-center justify-center h-full">
				<div class="text-center">
					<Spinner
						size="2xl"
						decorative
						--spinner-track="var(--border-default)"
						--spinner-accent="var(--sentiment-extreme)"
					/>
					<p class="loading-note" role="status">{$t.messages.loading}</p>
				</div>
			</div>
		</div>
	</div>
{:else if extremeState.filtered && options}
	<p class="category-description">{descriptions[selectedCategory]}</p>

	<!-- Chart Container -->
	<div
		bind:clientWidth={containerWidth}
		style="height: {isMobile ? '400px' : '500px'}; position: relative;"
		class="chart-container extreme-chart-container p-2 sm:p-4"
		role="img"
		aria-label="{chartTitle} — {chartSubtitle}"
	>
		{#if rows.length > 0}
			<Chart chartId="keyword-frequency-chart" {init} {options} />
		{:else}
			<p class="chart-empty">{$t.extremeAnalysis.noData}</p>
		{/if}
	</div>

	<p class="chart-note">
		{distinctive
			? $t.extremeAnalysis.distinctiveNote.replace('{opposite}', oppositeLabel)
			: $t.extremeAnalysis.countNote}
		{$t.extremeAnalysis.shareNote}
	</p>

	<!-- The category's size, in neutral text: the figures say nothing about
	     its pole, so they do not take a sentiment colour. -->
	<dl class="category-size">
		<div>
			<dt>{$t.extremeAnalysis.articleCount}</dt>
			<dd>{$num(categorySize)}</dd>
		</div>
		<div>
			<dt>{$t.extremeAnalysis.shareOfCorpus}</dt>
			<dd>{$pct(categoryShare, shareDigits(categoryShare))}</dd>
		</div>
	</dl>
{:else}
	<p class="chart-empty">{$t.messages.noData}</p>
{/if}

<ChartDataTable
	columns={distinctive
		? [
				{ label: chartTitle },
				{ label: $t.extremeAnalysis.articleCount, format: 'integer' },
				{
					label: $t.extremeAnalysis.oppositeCount.replace('{category}', oppositeLabel),
					format: 'integer'
				},
				{ label: $t.extremeAnalysis.distinctiveScore, format: 'decimal', digits: 2 }
			]
		: [{ label: chartTitle }, { label: $t.audit.count, format: 'integer' }]}
	rows={rows.map((k) =>
		distinctive ? [k.keyword, k.count, k.contrastCount ?? 0, k.score ?? 0] : [k.keyword, k.count]
	)}
	caption="{chartTitle} — {chartSubtitle}"
	filenamePrefix="keywords-{ranking}-{selectedCategory}-{selectedKeywordType}"
/>

<style>
	.loading-container {
		animation: fadeIn var(--timing-normal) ease-in-out;
	}

	@keyframes fadeIn {
		from {
			opacity: 0;
		}
		to {
			opacity: 1;
		}
	}

	/* Chart Container */
	.chart-container {
		background: var(--surface-muted);
		border: 1px solid var(--border-subtle);
	}

	.extreme-chart-container {
		background: var(--surface-card);
		border: 1px solid var(--border-subtle);
		border-top: 2px solid var(--sentiment-extreme);
		transition: border-color var(--timing-fast) var(--easing-default);
	}

	.extreme-chart-container:hover {
		border-color: var(--border-hover);
		border-top-color: var(--sentiment-extreme);
	}

	.category-description {
		margin: 0 0 var(--space-3);
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-secondary);
	}

	.category-size {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: var(--space-2) var(--space-6);
		margin: var(--space-4) 0 0;
		font-size: var(--font-size-sm);
	}

	.category-size div {
		display: flex;
		align-items: baseline;
		gap: var(--space-2);
	}

	.category-size dt {
		color: var(--text-muted);
	}

	.category-size dd {
		margin: 0;
		font-weight: var(--font-weight-semibold);
		font-variant-numeric: tabular-nums;
		color: var(--text-primary);
	}

	/* Reduced motion */
	@media (prefers-reduced-motion: reduce) {
		.loading-container,
		.extreme-chart-container {
			animation: none;
			transition: none;
		}
	}

	.loading-note {
		color: var(--text-secondary);
	}
</style>
