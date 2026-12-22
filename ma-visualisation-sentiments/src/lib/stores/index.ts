/**
 * Stores Index
 *
 * Central export point for all store modules. State is exposed exclusively
 * through the runes-based accessor objects (filterState, datasetState, …);
 * data-loading functions are re-exported alongside them.
 */

// ============================================
// Runes-based State Accessors
// ============================================

export { filterState } from './filters.svelte';
export { uiState } from './ui.svelte';
export { datasetState } from './datasets.svelte';
export { articleState } from './articles.svelte';
export { comparisonState } from './comparison.svelte';
export { type ArbiterStatistics } from './arbiter.svelte';
export {
	arbiterV2Evaluations,
	arbiterV2LoadState,
	arbiterV2Legend,
	arbiterV2Rows,
	arbiterV2Statistics,
	computeArbiterV2Statistics,
	getArbiterV2RowForArticle,
	loadArbiterV2Evaluations,
	loadArbiterV2Panel,
	retryArbiterV2Evaluations,
	publishedJudge,
	secondJudge,
	ARBITER_V2_DIMENSIONS,
	type ArbiterV2Dimension,
	type ArbiterV2DimensionBreakdown,
	type ArbiterV2LegendEntry,
	type ArbiterV2ModelShare,
	type ArbiterV2Row,
	type ArbiterV2Statistics,
	type PanelJudge
} from './arbiterV2.svelte';
export { extremeState } from './extreme-analysis.svelte';
export { keywordState } from './keywords.svelte';
export { placeState, type PlaceAggregate } from './places.svelte';
export {
	pairAgreement,
	panelAgreement,
	panelLeaveOneOut,
	panelApplicability,
	panelFlags,
	panelSlice,
	modelMarginals,
	modelPairAgreements,
	consensusRows,
	consensusModels,
	AGREEMENT_DIMENSIONS,
	DIMENSION_CATEGORIES,
	type AgreementDimension,
	type ApplicabilityAgreement,
	type ConsensusRow,
	type DimensionAgreement,
	type LeaveOneOutRow,
	type ModelMarginals,
	type PanelFlagBreakdown,
	type PanelReliability
} from './agreement.svelte';

// URL State (New modular implementation)
export {
	pendingArticleState,
	pendingComparisonArticleState,
	getCurrentState,
	parseURLState,
	buildURLSearchParams,
	applyURLState,
	updateURL,
	initializeURLState,
	clearAllFilters,
	clearSelectedArticle,
	handlePendingArticleSelection,
	handlePendingComparisonArticleSelection,
	clearSelectedComparison,
	VALID_VIEWS,
	VALID_DATASETS,
	VALID_PAIRS,
	URL_PARAMS,
	type URLState,
	type PendingArticleSelection,
	type ValidView,
	type ValidDataset
} from './url';

// ============================================
// Data-loading Functions
// ============================================

export {
	loadDatasetArticles,
	loadSpecificDataset,
	loadCurrentDataset,
	loadJustifications,
	retryJustifications,
	justificationsOf,
	justificationStatusOf,
	type Justifications,
	type JustificationStatus
} from './articles.svelte';

export { loadComparisonDatasets } from './comparison.svelte';
export { dataRequirements, type DataContext, type DataRequirement } from './dataRequirements';
export { ensureDataRequirements } from './dataLoading';

export { retryCurrentExtremeAnalysis } from './extreme-analysis.svelte';

export { loadPlaces } from './places.svelte';

// ============================================
// Arbiter Accessors (already runes-based)
// ============================================

export {
	arbiterEvaluations,
	arbiterLoadState,
	arbiterModelAIsFirst,
	getArbiterForArticle,
	arbiterStatistics,
	getActualModelName,
	loadArbiterEvaluations,
	retryArbiterEvaluations
} from './arbiter.svelte';
