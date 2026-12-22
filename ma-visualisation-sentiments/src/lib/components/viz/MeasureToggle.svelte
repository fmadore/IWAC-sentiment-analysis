<!--
  MeasureToggle Component

  The six ranking measures as two segmented controls: means of ordinal codes,
  and shares, which do not treat the steps of the scale as equal distances.
  Shared by the newspaper rankings and the subject chart.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.js';
	import type { RankingMeasure } from '#lib/utils/newspaperRanking.js';
	import ChartTypeToggle from './ChartTypeToggle.svelte';
	import SmileIcon from '@lucide/svelte/icons/smile';
	import PenLineIcon from '@lucide/svelte/icons/pen-line';
	import CrosshairIcon from '@lucide/svelte/icons/crosshair';
	import PlusIcon from '@lucide/svelte/icons/plus';
	import MinusIcon from '@lucide/svelte/icons/minus';
	import ScaleIcon from '@lucide/svelte/icons/scale';

	interface MeasureToggleProps {
		value: RankingMeasure;
		onChange: (value: RankingMeasure) => void;
		/** Title of the chart the measure applies to. */
		ariaLabel: string;
	}

	let { value, onChange, ariaLabel }: MeasureToggleProps = $props();

	const means = $derived([
		{ value: 'polarity', label: $t.filters.polarity, icon: SmileIcon },
		{ value: 'subjectivity', label: $t.filters.subjectivity, icon: PenLineIcon },
		{ value: 'centrality', label: $t.filters.centrality, icon: CrosshairIcon }
	]);
	const shares = $derived([
		{ value: 'positive', label: $t.ranking.positiveShort, icon: PlusIcon },
		{ value: 'negative', label: $t.ranking.negativeShort, icon: MinusIcon },
		{ value: 'net', label: $t.ranking.netShort, icon: ScaleIcon }
	]);
	const select = (next: string) => onChange(next as RankingMeasure);
</script>

<div class="measures">
	<ChartTypeToggle options={means} {value} onChange={select} {ariaLabel} />
	<ChartTypeToggle
		options={shares}
		{value}
		onChange={select}
		ariaLabel={`${ariaLabel} — ${$t.ranking.measureGroup}`}
	/>
</div>

<style>
	/* The two families stay together when the toolbar wraps. */
	.measures {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: var(--space-2);
	}
</style>
