/**
 * Comparison State Module
 *
 * Manages model comparison state and derived data using Svelte 5 runes.
 */

import type { Article, ComparisonData } from '#lib/types/data.js';
import { getModelsFromPair } from '#lib/types/data.js';
import { datasetState } from './datasets.svelte';
import { filterState } from './filters.svelte';
import { loadSpecificDataset, articleState } from './articles.svelte';
import {
	buildComparisonData,
	filterComparisons,
	comparablePopulation,
	computeComparisonStatistics,
	dimensionSubset,
	type ComparisonStatistics
} from './derivations';

export type { ComparisonStatistics };

// ============================================
// Svelte 5 Runes State
// ============================================

// Raw: the row holds the corpora's own (raw) analysis objects; see articles.svelte.ts.
let _selectedComparison = $state.raw<ComparisonData | null>(null);

// ============================================
// Derived State (reactive runes)
// ============================================

/*
 * The two selected corpora, each as its own derived. `articleState.datasets` is
 * replaced whenever any dataset lands — every background prefetch included —
 * but these resolve to the same array references unless one of the pair's own
 * datasets changed, so the 12k comparison rows below are rebuilt only then.
 */
const _pairModels = $derived(getModelsFromPair(datasetState.pair));
const _datasetA = $derived(articleState.datasets[_pairModels[0]]);
const _datasetB = $derived(articleState.datasets[_pairModels[1]]);

const _comparisonDataRune = $derived.by(() => {
	const [modelAId, modelBId] = _pairModels;
	const datasets: Record<string, Article[]> = {};
	if (_datasetA) datasets[modelAId] = _datasetA;
	if (_datasetB) datasets[modelBId] = _datasetB;
	return buildComparisonData(datasets, datasetState.isComparisonMode, datasetState.pair);
});

const _filteredComparisonsRune = $derived.by(() =>
	filterComparisons(
		_comparisonDataRune,
		filterState.discrepancy,
		filterState.countries,
		filterState.journals
	)
);

/** The selected dimension subset, or null when the selection total is `totalDiff`. */
const _dimensionSubsetRune = $derived(dimensionSubset(filterState.discrepancy.dimensions));

/** Every rated article of the selected corpus, whatever the discrepancy filter lists. */
const _populationRune = $derived.by(() =>
	comparablePopulation(_comparisonDataRune, filterState.countries, filterState.journals)
);

const _comparisonStatisticsRune = $derived.by(() => computeComparisonStatistics(_populationRune));

// ============================================
// Data Loading
// ============================================

/** Load datasets needed for comparison mode */
export const loadComparisonDatasets = async (fetchFunction: typeof fetch): Promise<void> => {
	const currentDatasets = articleState.datasets;
	const currentPair = datasetState.pair;

	const [modelAId, modelBId] = getModelsFromPair(currentPair);
	const datasetsToLoad: string[] = [];

	if (!currentDatasets[modelAId] || currentDatasets[modelAId].length === 0) {
		datasetsToLoad.push(modelAId);
	}
	if (!currentDatasets[modelBId] || currentDatasets[modelBId].length === 0) {
		datasetsToLoad.push(modelBId);
	}

	// Background loads: the comparison view derives its own readiness and error
	// state from the pair's per-dataset load states (see datasetReadiness).
	await Promise.all(
		datasetsToLoad.map((datasetId) =>
			loadSpecificDataset(datasetId, fetchFunction, { showLoading: false })
		)
	);
};

// ============================================
// Modern State Accessors (Recommended)
// ============================================

/**
 * Comparison state object with reactive getters and setters.
 * Use this API for new code.
 *
 * @example
 * // Read state
 * const data = comparisonState.data;
 *
 * // Write state
 * comparisonState.selected = comparison;
 *
 * // Get statistics
 * const stats = comparisonState.statistics;
 */
export const comparisonState = {
	// Selected comparison
	get selected() {
		return _selectedComparison;
	},
	set selected(value: ComparisonData | null) {
		_selectedComparison = value;
	},

	// Comparison data (reactive runes-based derivation)
	get data() {
		return _comparisonDataRune;
	},

	// Filtered comparisons (reactive runes-based derivation)
	get filtered() {
		return _filteredComparisonsRune;
	},

	/** The rows averages and rates describe: see `comparablePopulation`. */
	get population() {
		return _populationRune;
	},

	/**
	 * The dimension subset the filter selects (one or two dimensions), or null
	 * when there is none to single out. Pass it to `selectionDiff` for the total
	 * the range, the dimension rule and the discrepancy sort read.
	 */
	get dimensionSubset() {
		return _dimensionSubsetRune;
	},

	// Statistics (reactive runes-based derivation)
	get statistics() {
		return _comparisonStatisticsRune;
	}
};
