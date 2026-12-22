<!--
  PartialYearNote

  Says that the last year drawn is not a full one. The collection stops part of
  the way through it, so its bar or point reads as a collapse in coverage. The
  cut-off is a property of the corpus, never of the filters: it is read from
  every article of the selected model, and shown only while that year is drawn.
-->
<script lang="ts">
	import { articleState } from '#lib/stores/articles.svelte.js';
	import { datasetState } from '#lib/stores/datasets.svelte.js';
	import { currentLanguage, t } from '#lib/i18n/index.js';
	import { formatDate } from '#lib/i18n/utils.js';
	import { partialFinalYear } from '#lib/utils/chartAggregators.js';

	let { lastYear }: { lastYear: string | number | undefined } = $props();

	const cutOff = $derived(partialFinalYear(articleState.datasets[datasetState.selected] ?? []));
</script>

{#if cutOff && String(lastYear) === cutOff.year}
	<p class="chart-note">
		{$t.volume.partialYear
			.replaceAll('{year}', cutOff.year)
			.replace('{month}', formatDate(cutOff.month, $currentLanguage))}
	</p>
{/if}
