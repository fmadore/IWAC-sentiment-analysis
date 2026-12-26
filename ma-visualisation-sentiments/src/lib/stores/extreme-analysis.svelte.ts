/**
 * Extreme Analysis State Module
 *
 * The keyword analysis behind the Extremes view. Generation 2 computes it from
 * the selected model's scores and the shared keyword file; the archive reads
 * its frozen per-model files, so a published figure cannot move with a later
 * keyword refresh. Loading, dedup and failure are the shared resource's (see
 * `#lib/data/resource.svelte.ts`): a failed load is an `error` the view shows
 * with a Retry action, never a `null` that reads as "still loading" forever.
 */

import type { ExtremeAnalysisData } from '#lib/types/extremeAnalysis.js';
import type { DatasetId } from '#lib/types/data.js';
import { generationOf } from '#lib/domain/sentimentContract.js';
import {
	buildExtremeAnalysis,
	filterExtremeAnalysisData,
	loadExtremeAnalysisData
} from '#lib/utils/extremeAnalysis.js';
import { createResource, type ResourceState } from '#lib/data/resource.svelte.js';
import { articleState } from './articles.svelte';
import { datasetState } from './datasets.svelte';
import { filterState } from './filters.svelte';
import { keywordState, loadKeywords, retryKeywords } from './keywords.svelte';

/** The archive's frozen files; always published, so a 404 is a failure here. */
const archiveResource = createResource<DatasetId, ExtremeAnalysisData>((datasetId, fetchFunction) =>
	loadExtremeAnalysisData(datasetId, fetchFunction)
);

const isArchived = (datasetId: DatasetId) => generationOf(datasetId) === 'v1';

/** Selected model's corpus, isolated so unrelated background prefetches do not rebuild extremes. */
const _selectedArticles = $derived(articleState.datasets[datasetState.selected]);

/** Current extreme analysis for the selected dataset */
const _currentExtremeAnalysisRune = $derived.by((): ExtremeAnalysisData | null => {
	const model = datasetState.selected;
	if (isArchived(model)) return archiveResource.data(model);
	const articles = _selectedArticles;
	const keywords = keywordState.payload;
	return articles?.length && keywords ? buildExtremeAnalysis(model, articles, keywords) : null;
});

/** Filtered extreme analysis (respects country and newspaper filters) */
const _filteredExtremeAnalysisRune = $derived.by(() =>
	filterExtremeAnalysisData(
		_currentExtremeAnalysisRune,
		filterState.countries,
		filterState.journals
	)
);

/** Load what one model's analysis needs. Idempotent; never retries a failure unasked. */
export const loadExtremeAnalysis = (
	datasetId: DatasetId,
	fetchFunction: typeof fetch = fetch
): Promise<void> =>
	isArchived(datasetId)
		? archiveResource.ensure(datasetId, fetchFunction)
		: loadKeywords(fetchFunction);

/** Load the selected model's analysis again after a failure. */
export const retryCurrentExtremeAnalysis = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	isArchived(datasetState.selected)
		? archiveResource.retry(datasetState.selected, fetchFunction)
		: retryKeywords(fetchFunction);

export const extremeState = {
	/** Load state of what the selected model's analysis is read or built from. */
	get loadState(): ResourceState<unknown> {
		return isArchived(datasetState.selected)
			? archiveResource.state(datasetState.selected)
			: keywordState.loadState;
	},

	/** The selected model's analysis, or null until it is ready. */
	get current() {
		return _currentExtremeAnalysisRune;
	},

	/** The analysis narrowed to the selected countries and newspapers. */
	get filtered() {
		return _filteredExtremeAnalysisRune;
	}
};
