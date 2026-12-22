<script lang="ts">
	import ChartDataTable from '../common/ChartDataTable.svelte';
	import Chart from './CitableChart.svelte';
	import { articleCount, dec, num, pct } from '#lib/i18n/utils.js';
	import { init } from '#lib/utils/echartsSetup.js';
	import type { EChartsOption } from 'echarts';
	import { isCompactWidth } from '#lib/utils/viewport.svelte.js';
	import { useChartCardHeading } from '#lib/components/ui/chartCardHeading.svelte.js';
	import ChartHeading from './ChartHeading.svelte';

	import { articleState } from '#lib/stores/index.js';
	import type { Article } from '#lib/types/data.js';
	import { t, currentLanguage } from '#lib/i18n/index.js';
	import { sentimentLabel } from '#lib/i18n/utils.js';
	import DatasetBadge from '../ui/DatasetBadge.svelte';
	import {
		createStackedBarTooltipFormatter,
		tooltipHeader,
		tooltipPanel,
		tooltipRow
	} from '#lib/utils/chartFormatters.js';
	import { heatmapCell, labelledCells } from '#lib/utils/heatmapChart.js';
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import ChartTypeToggle from './ChartTypeToggle.svelte';
	import BarChart3Icon from '@lucide/svelte/icons/bar-chart-3';
	import GridIcon from '@lucide/svelte/icons/grid-3x3';
	import { spearman, spearmanInterval, interpretRho } from '#lib/utils/correlation.js';

	// Import centralized chart theme
	import {
		subjectivityColors,
		getTooltipConfig,
		getLegendConfig,
		getAxisLineStyle,
		getAxisLabelStyle,
		getSplitLineStyle,
		getGridConfig,
		getEmphasisConfig,
		getStaggeredAnimationDelay,
		sequentialShareRamp,
		chartColors
	} from '#lib/utils/chartTheme.js';

	// Ordre des polarités pour l'affichage (French values for data operations)
	const polarityOrder = [
		'Très négatif',
		'Négatif',
		'Neutre',
		'Positif',
		'Très positif',
		'Non applicable'
	];

	// Reactive translated polarity labels for display
	let translatedPolarityLabels = $derived(
		polarityOrder.map((polarity) => $sentimentLabel(polarity))
	);

	// Ordre des scores de subjectivité
	const subjectivityOrder = [1, 2, 3, 4, 5];

	// Reactive subjectivity labels that update with language changes
	let subjectivityLabels = $derived({
		1: $t.filters.veryObjectiveScore,
		2: $t.filters.ratherObjectiveScore,
		3: $t.filters.mixedScore,
		4: $t.filters.ratherSubjectiveScore,
		5: $t.filters.verySubjectiveScore
	});

	// Compact layout follows the chart's own width, not the window's.
	let containerWidth = $state<number>();
	let isMobile = $derived(isCompactWidth(containerWidth));

	/**
	 * Spearman's rho between polarity and subjectivity.
	 *
	 * This view has always shown the cross-tabulation and left "do these move
	 * together?" to the eye. Both scales are ordinal, so rank correlation is the
	 * right coefficient — Pearson's r would assume the gap from Négatif to
	 * Neutre is the same size as the gap from Positif to Très positif.
	 *
	 * 'Non applicable' is excluded: it is a refusal to rate, not a rating, and
	 * placing it anywhere on the polarity scale would manufacture a correlation.
	 */
	const POLARITY_RANK: Record<string, number> = {
		'Très négatif': 1,
		Négatif: 2,
		Neutre: 3,
		Positif: 4,
		'Très positif': 5
	};

	let correlation = $derived.by(() => {
		const polarities: number[] = [];
		const subjectivities: number[] = [];

		for (const article of articleState.filtered) {
			const analysis = article.sentiment_analysis;
			const polarity = analysis?.polarite ? POLARITY_RANK[analysis.polarite] : undefined;
			const subjectivity = analysis?.subjectivite_score;

			if (polarity === undefined || typeof subjectivity !== 'number') continue;

			polarities.push(polarity);
			subjectivities.push(subjectivity);
		}

		return spearman(polarities, subjectivities);
	});

	let rhoStrength = $derived(interpretRho(correlation.rho));

	/*
	 * A Fisher-z interval and n rather than a p-value: at roughly 12,000
	 * articles p is zero for any correlation visible in the chart, so it says
	 * nothing about how precisely rho is pinned down.
	 */
	let interval = $derived(spearmanInterval(correlation.rho, correlation.n));

	const aggregate = $derived.by(() => {
		const articles = articleState.filtered;

		// Structure: polarité -> subjectivité -> count
		const data: Record<string, Record<number, number>> = {};
		let articlesAnalyzed = 0;

		// Initialiser la structure de données
		polarityOrder.forEach((polarity) => {
			data[polarity] = {};
			subjectivityOrder.forEach((subj) => {
				data[polarity][subj] = 0;
			});
		});

		// Compter les articles
		articles.forEach((article: Article) => {
			if (
				article.sentiment_analysis?.polarite &&
				article.sentiment_analysis?.subjectivite_score !== undefined
			) {
				const polarity = article.sentiment_analysis.polarite;
				const subjectivity = article.sentiment_analysis.subjectivite_score;

				if (data[polarity] && subjectivity !== null && subjectivity >= 1 && subjectivity <= 5) {
					data[polarity][subjectivity]++;
					articlesAnalyzed++;
				}
			}
		});

		// Créer les séries pour chaque score de subjectivité
		return { data, articlesAnalyzed };
	});
	const headingSubtitle = $derived(`${$articleCount(aggregate.articlesAnalyzed)}`);
	const heading = useChartCardHeading(() => ({
		title: $t.charts.polaritySubjectivityDistribution,
		subtitle: headingSubtitle
	}));
	const polarityTotals = $derived(
		polarityOrder.map((polarity) =>
			subjectivityOrder.reduce((sum, score) => sum + aggregate.data[polarity][score], 0)
		)
	);

	const layoutOptions = $derived([
		{ value: 'bar', label: $t.correlation.countsLayout, icon: BarChart3Icon },
		{ value: 'heatmap', label: $t.correlation.sharesLayout, icon: GridIcon }
	]);

	/**
	 * Column shares rather than counts: two polarities hold most of the corpus,
	 * so on the count axis every other column, and with it the relation the view
	 * is about, is a sliver.
	 */
	const shareOptions = $derived.by(() => {
		const currentT = $t;
		const { data } = aggregate;
		// A polarity no article has takes no column: it would have no shares.
		const columns = polarityOrder.flatMap((_, i) => (polarityTotals[i] > 0 ? [i] : []));
		return {
			backgroundColor: 'transparent',
			tooltip: {
				...getTooltipConfig(isMobile),
				trigger: 'item',
				formatter: (params: unknown) => {
					const [column, y, share] = (params as { value: [number, number, number] }).value;
					const x = columns[column];
					const score = subjectivityOrder[y];
					return tooltipPanel(
						240,
						tooltipHeader(translatedPolarityLabels[x]),
						tooltipRow(
							currentT.filters.subjectivity,
							subjectivityLabels[score as keyof typeof subjectivityLabels]
						),
						tooltipRow(currentT.correlation.shareOfPolarity, $pct(share, 1)),
						tooltipRow(
							currentT.common.articles,
							`${$num(data[polarityOrder[x]][score])} / ${$num(polarityTotals[x])}`
						)
					);
				}
			},
			grid: { top: 8, bottom: 8, left: 8, right: 8, containLabel: true },
			xAxis: {
				type: 'category',
				data: columns.map((i) => `${translatedPolarityLabels[i]}\nn = ${$num(polarityTotals[i])}`),
				axisLabel: { ...getAxisLabelStyle(isMobile), interval: 0, rotate: isMobile ? 60 : 0 },
				axisLine: getAxisLineStyle(),
				axisTick: { show: false }
			},
			yAxis: {
				type: 'category',
				data: subjectivityOrder.map(
					(score) => subjectivityLabels[score as keyof typeof subjectivityLabels]
				),
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					interval: 0,
					width: isMobile ? 84 : 160,
					overflow: 'break'
				},
				axisLine: getAxisLineStyle(),
				axisTick: { show: false }
			},
			visualMap: {
				show: false,
				min: 0,
				max: 1,
				dimension: 2,
				inRange: { color: [...sequentialShareRamp] }
			},
			series: [
				{
					...labelledCells(([, , share]) => $pct(share, 0)),
					name: currentT.correlation.shareOfPolarity,
					data: columns.flatMap((column, x) =>
						subjectivityOrder.map((score, y) => {
							const share = data[polarityOrder[column]][score] / polarityTotals[column];
							return heatmapCell([x, y, share], share);
						})
					)
				}
			]
		} as EChartsOption;
	});

	let options = $derived.by(() => {
		const { data } = aggregate;
		const series = subjectivityOrder.map((subjScore) => ({
			name: subjectivityLabels[subjScore as keyof typeof subjectivityLabels],
			type: 'bar' as const,
			data: polarityOrder.map((polarity) => data[polarity][subjScore]),
			itemStyle: {
				color: subjectivityColors[subjScore as keyof typeof subjectivityColors],
				borderRadius: 0
			},
			emphasis: getEmphasisConfig(),
			...getStaggeredAnimationDelay()
		}));

		const tooltipConfig = getTooltipConfig(isMobile);

		return {
			backgroundColor: 'transparent',
			tooltip: {
				...tooltipConfig,
				trigger: 'axis',
				axisPointer: {
					type: 'shadow',
					shadowStyle: {
						color: chartColors.axis.pointerShadow
					}
				},
				formatter: createStackedBarTooltipFormatter({
					getTotalLabel: () => $t.common.total,
					lang: () => $currentLanguage,
					headerKey: 'name',
					sort: false,
					totalSuffix: () => $t.common.articles
				})
			},
			legend: {
				...getLegendConfig(isMobile),
				data: subjectivityOrder.map(
					(s) => subjectivityLabels[s as keyof typeof subjectivityLabels]
				),
				top: 0
			},
			grid: getGridConfig(isMobile, { hasLegendTop: true }),
			xAxis: {
				type: 'category',
				data: translatedPolarityLabels,
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					interval: 0,
					rotate: isMobile ? 45 : 0
				},
				axisLine: getAxisLineStyle(),
				axisTick: {
					alignWithLabel: true,
					lineStyle: { color: chartColors.axis.tickLine }
				}
			},
			yAxis: {
				type: 'value',
				name: $t.filters.numberOfArticles,
				nameLocation: 'middle',
				nameGap: 50,
				axisLabel: {
					...getAxisLabelStyle(isMobile),
					formatter: (value: number) => $num(value)
				},
				axisLine: getAxisLineStyle(),
				splitLine: getSplitLineStyle(),
				nameTextStyle: {
					color: chartColors.text.secondary,
					fontSize: isMobile ? 11 : 12,
					fontFamily:
						'"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
				}
			},
			series: series
		} as EChartsOption;
	});
</script>

{#if !heading.inCard}
	<ChartHeading title={$t.charts.polaritySubjectivityDistribution} subtitle={headingSubtitle} />
{/if}
{#if articleState.filtered.length > 0}
	<div class="chart-toolbar">
		<DatasetBadge size="sm" />
		<ChartTypeToggle
			options={layoutOptions}
			value={viewOptionsState.correlationChart}
			onChange={(value) => (viewOptionsState.correlationChart = value as 'bar' | 'heatmap')}
			ariaLabel={$t.charts.polaritySubjectivityDistribution}
		/>
	</div>

	<div
		style="height: {isMobile ? '450px' : '500px'}; position: relative;"
		class="chart-container p-2 sm:p-4"
		bind:clientWidth={containerWidth}
		role="img"
		aria-label={$t.charts.polaritySubjectivityDistribution}
	>
		<!-- Keyed for the same reason as the Hijri chart: ECharts merges options. -->
		{#key viewOptionsState.correlationChart}
			<Chart
				chartId="correlation-chart"
				{init}
				options={viewOptionsState.correlationChart === 'heatmap' ? shareOptions : options}
			/>
		{/key}
	</div>
	{#if viewOptionsState.correlationChart === 'heatmap'}
		<p class="chart-note">{$t.correlation.sharesNote}</p>
	{/if}

	{#if !Number.isNaN(correlation.rho)}
		<!-- The coefficient the chart implies but never stated. Sits below the
		     chart as a statistics line rather than inside a tooltip. -->
		<p class="correlation-readout">
			<span class="stat">
				<span class="stat-key">{$t.correlation.spearman}</span>
				<span class="stat-value">{$dec(correlation.rho, 3)}</span>
			</span>
			{#if rhoStrength}
				<span class="stat">
					<span class="stat-key">{$t.correlation.strengthLabel}</span>
					<span class="stat-value">{$t.correlation.strength[rhoStrength]}</span>
				</span>
			{/if}
			{#if Number.isFinite(interval.lower)}
				<span class="stat">
					<span class="stat-key">{$t.reliability.correlationInterval}</span>
					<span class="stat-value">[{$dec(interval.lower, 3)}, {$dec(interval.upper, 3)}]</span>
				</span>
			{/if}
			<span class="stat">
				<span class="stat-key">n</span>
				<span class="stat-value">{$num(correlation.n)}</span>
			</span>
		</p>
		<p class="correlation-note">
			{$t.correlation.rhoNote}
			{$t.reliability.correlationIntervalNote}
		</p>
	{/if}
	<ChartDataTable
		columns={[
			{ label: $t.filters.polarity },
			...subjectivityOrder.map((score) => ({
				label: subjectivityLabels[score as keyof typeof subjectivityLabels],
				format: 'integer' as const
			}))
		]}
		rows={polarityOrder.map((label, i) => [
			translatedPolarityLabels[i],
			...subjectivityOrder.map((score) => aggregate.data[label][score])
		])}
		caption={$t.charts.polaritySubjectivityDistribution}
		filenamePrefix="polarity-subjectivity"
	/>
{:else}
	<p class="chart-empty">{$t.table.noFilteredArticles}</p>
{/if}

<style>
	/* Wire-service statistics line: monospace, tabular, sits under the chart. */
	.correlation-readout {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-5);
		justify-content: center;
		margin: var(--space-4) 0 0;
		padding-top: var(--space-3);
		border-top: 1px solid var(--border-subtle);
	}

	.stat {
		display: flex;
		align-items: baseline;
		gap: var(--space-2);
	}

	.stat-key {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: var(--font-weight-semibold);
		letter-spacing: var(--tracking-wider);
		/* Deliberately NOT uppercased. Uppercase turns ρ into Ρ, which is
		   indistinguishable from a Latin P, and n/p are lowercase italics by
		   statistical convention — capitalising them is wrong notation. */
		color: var(--text-muted);
	}

	.stat-value {
		font-family: var(--font-mono);
		font-size: var(--font-size-sm);
		font-variant-numeric: tabular-nums;
		color: var(--text-primary);
	}

	.correlation-note {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		line-height: var(--line-height-relaxed);
		color: var(--text-muted);
		max-width: var(--prose-width);
		margin: var(--space-3) auto 0;
		text-align: center;
	}
</style>
