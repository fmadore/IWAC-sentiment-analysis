<script lang="ts">
	import SentimentChart from '#lib/components/viz/SentimentChart.svelte';
	import SentimentTrendsChart from '#lib/components/viz/SentimentTrendsChart.svelte';
	import SubjectivityChart from '#lib/components/viz/SubjectivityChart.svelte';
	import CentralityChart from '#lib/components/viz/CentralityChart.svelte';
	import SubjectivityTrendsChart from '#lib/components/viz/SubjectivityTrendsChart.svelte';
	import HistoricalModelTrends from '#lib/components/viz/HistoricalModelTrends.svelte';
	import CorrelationChart from '#lib/components/viz/CorrelationChart.svelte';
	import VolumeChart from '#lib/components/viz/VolumeChart.svelte';
	import NewspaperTimeline from '#lib/components/viz/NewspaperTimeline.svelte';
	import CentralityHeatmap from '#lib/components/viz/CentralityHeatmap.svelte';
	import HijriSeasonalityChart from '#lib/components/viz/HijriSeasonalityChart.svelte';
	import NewspaperRankingChart from '#lib/components/viz/NewspaperRankingChart.svelte';
	import NewspaperRankMatrix from '#lib/components/viz/NewspaperRankMatrix.svelte';
	import SubjectSentimentChart from '#lib/components/viz/SubjectSentimentChart.svelte';
	import ChartCard from '#lib/components/ui/ChartCard.svelte';

	type ChartView =
		| 'charts'
		| 'trends'
		| 'correlation'
		| 'volume'
		| 'seasonality'
		| 'heatmap'
		| 'ranking'
		| 'subjects';
	let { view }: { view: ChartView } = $props();
</script>

{#if view === 'charts'}
	<div class="space-y-4 sm:space-y-6">
		<ChartCard><SentimentChart /></ChartCard>
		<ChartCard><SubjectivityChart /></ChartCard>
		<ChartCard><CentralityChart /></ChartCard>
	</div>
{:else if view === 'trends'}
	<ChartCard class="mb-6"><HistoricalModelTrends /></ChartCard>
	<ChartCard class="mb-6"><SentimentTrendsChart /></ChartCard>
	<ChartCard><SubjectivityTrendsChart /></ChartCard>
{:else if view === 'correlation'}
	<ChartCard><CorrelationChart /></ChartCard>
{:else if view === 'volume'}
	<ChartCard class="mb-6"><NewspaperTimeline /></ChartCard>
	<ChartCard><VolumeChart /></ChartCard>
{:else if view === 'seasonality'}
	<ChartCard><HijriSeasonalityChart /></ChartCard>
{:else if view === 'heatmap'}
	<ChartCard><CentralityHeatmap /></ChartCard>
{:else if view === 'ranking'}
	<ChartCard class="mb-6"><NewspaperRankingChart /></ChartCard>
	<ChartCard><NewspaperRankMatrix /></ChartCard>
{:else if view === 'subjects'}
	<ChartCard><SubjectSentimentChart /></ChartCard>
{/if}
