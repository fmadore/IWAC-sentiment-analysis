<!--
  SubjectivityChart Component

  Thin wrapper configuring DimensionDistributionChart for the subjectivity
  dimension (stacked bars by newspaper / global pie).
-->
<script lang="ts">
	import DimensionDistributionChart from './DimensionDistributionChart.svelte';
	import { t } from '#lib/i18n/index.js';
	import { scaleLabels } from '#lib/i18n/utils.js';
	import { getSubjectivityLabel } from '#lib/utils/chartAggregators.js';
	import { subjectivityColorsByLabel } from '#lib/utils/chartTheme.js';

	// French labels for data lookup (data is stored in French)
	const frenchSubjectivityLabels = [
		'Factuel',
		'Plutôt factuel',
		'Mixte',
		'Plutôt subjectif',
		'Subjectif'
	];

	// The five ranks. A missing score is no category: it is counted under the
	// chart as excluded, as a missing polarity or centrality is.
	let subjectivityLabels = $derived(
		$scaleLabels('subjectivity').slice(0, frenchSubjectivityLabels.length)
	);
</script>

<DimensionDistributionChart
	dimension="subjectivity"
	frenchLabels={frenchSubjectivityLabels}
	translatedLabels={subjectivityLabels}
	getKey={(article) => {
		const score = article.sentiment_analysis?.subjectivite_score;
		return score == null ? null : getSubjectivityLabel(score);
	}}
	getColor={(frenchLabel) =>
		subjectivityColorsByLabel[frenchLabel as keyof typeof subjectivityColorsByLabel]}
	title={$t.charts.subjectivityDistribution}
	seriesName={$t.filters.subjectivity}
	seriesIdPrefix="subjectivity"
	ariaLabel={$t.charts.subjectivityDistribution}
/>
