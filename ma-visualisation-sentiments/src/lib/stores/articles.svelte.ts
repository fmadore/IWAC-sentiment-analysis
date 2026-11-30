import { scheduleSmartPrefetch, type PrefetchTask } from '#lib/data/prefetch.js';
/**
 * Articles State Module
 *
 * Manages article data, loading, and filtering using Svelte 5 runes.
 */

import { SvelteMap, SvelteSet } from 'svelte/reactivity';
import { DEV } from 'esm-env';
import type { Article, DatasetId, LoadState, SentimentAnalysis } from '#lib/types/data.js';
import { datasetState } from './datasets.svelte';
import { filterState } from './filters.svelte';
import { uiState } from './ui.svelte';
import { filterArticles, computeAvailableJournals } from './derivations';
import { parseJustificationFile } from '#lib/data/validation.js';
import { unique } from '#lib/utils/collections.js';
import {
	fetchJSON,
	loadDatasetArticles,
	applyJustifications
} from '#lib/data/articleRepository.js';
export {
	mapArticleProperties,
	joinArticles,
	applyJustifications,
	loadDatasetArticles
} from '#lib/data/articleRepository.js';
import {
	JUSTIFICATION_SHARD_COUNT,
	getPairModels,
	isDatasetId,
	justificationShard
} from '#lib/domain/sentimentContract.js';

// ============================================
// Svelte 5 Runes State
// ============================================

/*
 * The corpora are held as `$state.raw`: every model of a generation × 12,348 articles
 * that are replaced wholesale, never edited through the store. Deep `$state`
 * wrapped every article and its analysis in a Proxy and gave every property a
 * signal the first time an aggregate read it, so each filter pass paid a trap
 * and a dependency per field read. Measured in the production build, filter
 * changes were roughly 2–3× slower that way.
 *
 * The one in-place write is the justification prose, merged into the existing
 * analysis objects on demand (see `applyJustifications`). Raw state does not
 * see it, so the merge bumps `_justificationVersion`, and the views that show
 * prose read it through `justificationsOf`.
 */
let _datasetArticles = $state.raw<Record<string, Article[]>>({});
let _selectedArticle = $state.raw<Article | null>(null);
let _loadStates = $state.raw<Partial<Record<DatasetId, LoadState<Article[]>>>>({});
const _justificationErrors = $state<Partial<Record<DatasetId, Error>>>({});
let _justificationVersion = $state(0);

function setLoadState(datasetId: DatasetId, state: LoadState<Article[]>): void {
	_loadStates = { ..._loadStates, [datasetId]: state };
}

// ============================================
// Derived State (reactive runes)
// ============================================

/*
 * The corpora the derivations below read, each isolated in its own derived.
 * `_datasetArticles` is replaced whenever any dataset lands — every background
 * prefetch included — but these resolve to the same array reference unless the
 * dataset they name changed, so a prefetch arriving on a cold load no longer
 * re-filters the active corpus (and re-renders every chart reading it).
 * `comparison.svelte.ts` isolates the pair's corpora the same way.
 */
const _activeCorpus = $derived(
	datasetState.isComparisonMode ? undefined : _datasetArticles[datasetState.selected]
);
const _journalCorpora = $derived.by(() =>
	datasetState.isComparisonMode
		? getPairModels(datasetState.pair).map((id: DatasetId) => _datasetArticles[id])
		: [_datasetArticles[datasetState.selected]]
);
/** Same array as long as every corpus in it is the same array. */
let _journalCorporaStable: (Article[] | undefined)[] = [];
const _journalSources = $derived.by(() => {
	const next = _journalCorpora;
	const prev = _journalCorporaStable;
	if (next.length !== prev.length || next.some((corpus, i) => corpus !== prev[i])) {
		_journalCorporaStable = next;
	}
	return _journalCorporaStable;
});

/** Filtered articles based on all active filters */
const _filteredArticlesRune = $derived.by(() => {
	if (datasetState.isComparisonMode) {
		return [];
	}
	return filterArticles(_activeCorpus || [], {
		countries: filterState.countries,
		journals: filterState.journals,
		polarities: filterState.polarities,
		subjectivities: filterState.subjectivities,
		centralities: filterState.centralities
	});
});

/** Available journals based on selected countries */
const _availableJournalsRune = $derived.by(() => {
	// In comparison mode the journals must come from the pair actually being
	// compared, not from a fixed pair of models.
	const articles = _journalSources.flatMap((corpus) => corpus || []);
	return computeAvailableJournals(articles, filterState.countries);
});

// ============================================
// In-flight Load Tracking
// ============================================

/**
 * One promise per dataset currently being fetched. Foreground loads,
 * comparison loads and background prefetch all go through this map, so a
 * dataset is never fetched twice concurrently (the old length-based checks
 * were check-then-act races between the effects in +page.svelte and the
 * prefetch queue). No AbortController: every dataset ends up cached for
 * comparison/prefetch anyway, so a load started for a dataset the user
 * switched away from is still useful. The selected dataset's articles are
 * always read as `datasets[selected]`; there is no second copy to keep in step.
 *
 * Plain Map, not SvelteMap: this is internal plumbing that is never rendered
 * and is read from inside `$effect`s. Svelte tracks reads transitively through
 * synchronous calls, so a reactive map would make every caller depend on it —
 * each set()/delete() would invalidate the effect that triggered it and the
 * effect would immediately call again. See extreme-analysis.svelte.ts, where
 * that loop was measured at 14 loader entries per page load.
 */
// eslint-disable-next-line svelte/prefer-svelte-reactivity -- reactivity here causes an effect loop
const inFlightLoads = new Map<DatasetId, Promise<Article[]>>();
let foregroundLoadCount = 0;

// ============================================
// Data Loading Functions
// ============================================

/** True once a dataset's articles are in the store */
const isDatasetLoaded = (datasetId: DatasetId): boolean =>
	_loadStates[datasetId]?.status === 'ready';

export interface DatasetLoadOptions {
	/** Drive the page-level loading indicator (foreground loads only). */
	showLoading?: boolean;
	/**
	 * Load again after a failure. Only a Retry button passes it: like
	 * `createResource.ensure`, an implicit request never replaces the error a
	 * reader is looking at with a silent re-fetch.
	 */
	force?: boolean;
}

/**
 * Load a specific dataset into the store. Idempotent and race-free: an
 * already-loaded dataset resolves immediately, and concurrent callers of a
 * loading dataset await the same underlying fetch. A failed dataset rejects
 * with its recorded error until a caller passes `force`.
 */
export const loadSpecificDataset = async (
	datasetId: string,
	fetchFunction: typeof fetch,
	options: DatasetLoadOptions = {}
): Promise<void> => {
	const { showLoading = true, force = false } = options;
	if (!isDatasetId(datasetId)) throw new Error(`Dataset ${datasetId} not found`);

	if (isDatasetLoaded(datasetId)) return;

	// Rejecting (rather than resolving) keeps callers such as
	// `loadJustifications` from proceeding as if the articles were there.
	const current = _loadStates[datasetId];
	if (current?.status === 'error' && !force) throw current.error;

	let load = inFlightLoads.get(datasetId);
	if (!load) {
		const dataset = datasetState.available.find((d) => d.id === datasetId);
		if (!dataset) {
			throw new Error(`Dataset ${datasetId} not found`);
		}
		setLoadState(datasetId, { status: 'loading' });
		load = loadDatasetArticles(dataset.file, datasetId, fetchFunction)
			.then((articles) => {
				articleState.updateDatasets(datasetId, articles);
				setLoadState(datasetId, { status: 'ready', data: articles });
				return articles;
			})
			.catch((error: unknown) => {
				const normalizedError = error instanceof Error ? error : new Error(String(error));
				setLoadState(datasetId, { status: 'error', error: normalizedError });
				throw normalizedError;
			})
			.finally(() => {
				inFlightLoads.delete(datasetId);
			});
		inFlightLoads.set(datasetId, load);
	}

	// Only show loading indicator for foreground loads, not background prefetch
	if (showLoading) {
		foregroundLoadCount++;
		uiState.isLoadingDataset = foregroundLoadCount > 0;
	}

	try {
		await load;
	} finally {
		if (showLoading) {
			foregroundLoadCount = Math.max(0, foregroundLoadCount - 1);
			uiState.isLoadingDataset = foregroundLoadCount > 0;
		}
	}
};

// ============================================
// Justifications (lazy)
// ============================================

/** Datasets whose prose has already been merged in. */
const justificationsLoaded = new SvelteSet<DatasetId>();
/** Shards already merged and one promise per shard currently being fetched. */
const loadedJustificationShards = new SvelteMap<DatasetId, SvelteSet<number>>();
// eslint-disable-next-line svelte/prefer-svelte-reactivity -- internal plumbing read inside effects
const justificationLoads = new Map<string, Promise<void>>();
/**
 * The error each shard's last attempt ended in, keyed `${datasetId}:${shard}`.
 * Reactive, because the views read it through `justificationStatusOf`; only
 * the loader writes it. A shard is cleared from here the moment it is
 * requested again, so a retry reads as loading, not as the old failure, and a
 * failed shard is never added to `loadedJustificationShards`.
 */
const failedJustificationShards = new SvelteMap<string, Error>();

const shardKey = (datasetId: DatasetId, shard: number): string => `${datasetId}:${shard}`;
const toError = (error: unknown): Error =>
	error instanceof Error ? error : new Error(String(error));

async function loadJustificationShard(
	datasetId: DatasetId,
	shard: number,
	fetchFunction: typeof fetch
): Promise<void> {
	const loaded = loadedJustificationShards.get(datasetId) ?? new SvelteSet<number>();
	if (!loadedJustificationShards.has(datasetId)) loadedJustificationShards.set(datasetId, loaded);
	if (loaded.has(shard)) return;

	const key = shardKey(datasetId, shard);
	const existing = justificationLoads.get(key);
	if (existing) return existing;

	failedJustificationShards.delete(key);
	const load = (async () => {
		const data = parseJustificationFile(
			await fetchJSON(
				`/data/iwac_justifications_${datasetId}_${shard.toString().padStart(2, '0')}.json`,
				fetchFunction
			),
			datasetId,
			shard
		);
		applyJustifications(_datasetArticles[datasetId] ?? [], data.justifications);
		loaded.add(shard);
		// The corpora are raw state: announce the in-place prose write.
		_justificationVersion++;
	})()
		.catch((error: unknown) => {
			const normalized = toError(error);
			failedJustificationShards.set(key, normalized);
			throw normalized;
		})
		.finally(() => justificationLoads.delete(key));

	justificationLoads.set(key, load);
	return load;
}

/**
 * Fetch and merge a model's justification prose.
 *
 * Idempotent and deduped: the detail modal, the comparison detail and the CSV
 * export can all ask at once and only one request goes out. Ensures the
 * dataset's articles are present first, since there is nothing to merge into
 * otherwise. A failed shard is recorded for `justificationStatusOf` and never
 * marked loaded, so a later request — a reopened dialog or the Retry button
 * (`retryJustifications`) — fetches it again. The app stays usable without
 * prose (scores, charts and filters never need it).
 */
export const loadJustifications = async (
	datasetId: DatasetId,
	fetchFunction: typeof fetch = fetch,
	articleIds?: Array<string | number>
): Promise<void> => runJustificationLoad(datasetId, fetchFunction, articleIds, false);

/**
 * The Retry behind a justification load error: re-requests the shards holding
 * `articleIds` (every shard without them) and, if the model's articles
 * themselves failed, forces that load too — an implicit request never does.
 */
export const retryJustifications = async (
	datasetId: DatasetId,
	articleIds?: Array<string | number>,
	fetchFunction: typeof fetch = fetch
): Promise<void> => runJustificationLoad(datasetId, fetchFunction, articleIds, true);

async function runJustificationLoad(
	datasetId: DatasetId,
	fetchFunction: typeof fetch,
	articleIds: Array<string | number> | undefined,
	force: boolean
): Promise<void> {
	if (justificationsLoaded.has(datasetId)) return;
	const shards = articleIds
		? unique(articleIds.map(justificationShard))
		: Array.from({ length: JUSTIFICATION_SHARD_COUNT }, (_, index) => index);
	// A Retry reads as loading at once, even while it waits on the articles.
	if (force)
		for (const shard of shards) failedJustificationShards.delete(shardKey(datasetId, shard));
	try {
		try {
			await loadSpecificDataset(datasetId, fetchFunction, { showLoading: false, force });
		} catch (error) {
			// Nothing was fetched, but the prose these shards hold cannot be shown:
			// report them as failed rather than leave them loading forever.
			const normalized = toError(error);
			for (const shard of shards) {
				if (!loadedJustificationShards.get(datasetId)?.has(shard)) {
					failedJustificationShards.set(shardKey(datasetId, shard), normalized);
				}
			}
			throw normalized;
		}

		// A bounded batch avoids opening 32 HTTP connections for a CSV export.
		for (let start = 0; start < shards.length; start += 8) {
			await Promise.all(
				shards
					.slice(start, start + 8)
					.map((shard) => loadJustificationShard(datasetId, shard, fetchFunction))
			);
		}
		if (
			!articleIds &&
			(loadedJustificationShards.get(datasetId)?.size ?? 0) === JUSTIFICATION_SHARD_COUNT
		) {
			justificationsLoaded.add(datasetId);
		}
		delete _justificationErrors[datasetId];
	} catch (error) {
		_justificationErrors[datasetId] = toError(error);
		console.error(`Error fetching justifications for ${datasetId}:`, error);
		throw error;
	}
}

/**
 * Where one article's prose for one model stands:
 * - `loaded` — its shard is merged; an empty field means the model gave no
 *   reason, and only then may a view say so;
 * - `error` — the shard's last attempt failed (`error` carries why);
 * - `loading` — requested and in flight, or not requested yet. Every view that
 *   shows prose requests it on mount, so the two are not told apart.
 *
 * Reactive: a view re-renders when the shard lands, fails or is retried.
 */
export type JustificationStatus =
	{ status: 'loading' } | { status: 'loaded' } | { status: 'error'; error: Error };

export function justificationStatusOf(
	datasetId: DatasetId,
	articleId: string | number
): JustificationStatus {
	const shard = justificationShard(articleId);
	if (justificationsLoaded.has(datasetId) || loadedJustificationShards.get(datasetId)?.has(shard)) {
		return { status: 'loaded' };
	}
	const error = failedJustificationShards.get(shardKey(datasetId, shard));
	return error ? { status: 'error', error } : { status: 'loading' };
}

export interface Justifications {
	polarity: string | null;
	subjectivity: string | null;
	centrality: string | null;
}

/**
 * An analysis's justification prose, read so the caller re-renders when a
 * shard is merged. Prose is written in place into raw state, so reading the
 * fields directly would show nothing until something else re-rendered.
 */
export function justificationsOf(analysis: SentimentAnalysis | null | undefined): Justifications {
	void _justificationVersion;
	return {
		polarity: analysis?.polarite_justification ?? null,
		subjectivity: analysis?.subjectivite_justification ?? null,
		centrality: analysis?.centralite_justification ?? null
	};
}

/**
 * Load only the currently selected dataset (lazy loading). `force` is the
 * page-level Retry; see `DatasetLoadOptions`.
 */
export const loadCurrentDataset = async (
	fetchFunction: typeof fetch,
	options: { force?: boolean } = {}
): Promise<void> => {
	const currentDatasetId = datasetState.selected;

	await loadSpecificDataset(currentDatasetId, fetchFunction, { force: options.force });

	prefetchOtherDatasets(currentDatasetId, fetchFunction);
};

// ============================================
// Smart Prefetching
// ============================================

const prefetchOtherDatasets = async (
	currentDatasetId: DatasetId,
	fetchFunction: typeof fetch
): Promise<void> => {
	// Only the active generation: the archived models are never compared against
	// the current ones, so prefetching them would be pure waste.
	const datasets = datasetState.availableInGeneration;
	const prefetchQueue: PrefetchTask[] = [];

	// Priority 2: Other main datasets (for comparison mode). Dedup against
	// loaded data and in-flight loads happens inside loadSpecificDataset, so
	// the queue only needs a cheap pre-filter to avoid useless queue entries.
	datasets
		.filter((dataset) => dataset.id !== currentDatasetId)
		.filter((dataset) => !isDatasetLoaded(dataset.id) && !inFlightLoads.has(dataset.id))
		.forEach((dataset) => {
			prefetchQueue.push({
				id: dataset.id,
				type: 'dataset',
				priority: 2,
				loader: () =>
					// showLoading: false prevents UI flashing during background prefetch
					_loadStates[dataset.id]?.status === 'error'
						? Promise.resolve()
						: loadSpecificDataset(dataset.id, fetchFunction, { showLoading: false })
			});
		});

	if (prefetchQueue.length === 0) {
		return;
	}

	prefetchQueue.sort((a, b) => a.priority - b.priority);
	if (DEV) {
		console.log(
			`[Prefetch] Queue: ${prefetchQueue.map((t) => `${t.id}(P${t.priority})`).join(', ')}`
		);
	}
	scheduleSmartPrefetch(prefetchQueue);
};

// ============================================
// Modern State Accessors (Recommended)
// ============================================

/**
 * Article state object with reactive getters and setters.
 * Use this API for new code.
 *
 * @example
 * // Read state
 * const articles = articleState.datasets['chatgpt'];
 *
 * // Write state
 * articleState.selected = article;
 *
 * // Get filtered
 * const filtered = articleState.filtered;
 */
export const articleState = {
	// All dataset articles
	get datasets() {
		return _datasetArticles;
	},

	// Selected article
	get selected() {
		return _selectedArticle;
	},
	set selected(value: Article | null) {
		_selectedArticle = value;
	},

	// Filtered articles (reactive runes-based derivation)
	get filtered() {
		return _filteredArticlesRune;
	},

	// Available journals (reactive runes-based derivation)
	get journals() {
		return _availableJournalsRune;
	},

	get loadStates() {
		return _loadStates;
	},
	get currentLoadState(): LoadState<Article[]> {
		return _loadStates[datasetState.selected] ?? { status: 'idle' };
	},
	get justificationErrors() {
		return _justificationErrors;
	},

	// Update datasets
	updateDatasets(datasetId: DatasetId, articles: Article[]) {
		_datasetArticles = { ..._datasetArticles, [datasetId]: articles };
	}
};
