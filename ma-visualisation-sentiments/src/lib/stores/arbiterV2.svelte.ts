/**
 * Generation-2 arbiter state — one panel-wide verdict per article.
 *
 * Deliberately a separate module from `arbiter.svelte.ts` rather than a branch
 * inside it. The v1 store is pairwise all the way down (`model_a_is_first`,
 * "first model in the pair", two-way percentages) and has to stay byte-stable
 * for the archive; a whole panel is a different question with a different
 * answer shape — and the panel has since grown from three models to five
 * without any of this needing to know how many there are.
 *
 * One file, loaded once through the shared resource: a 404 is `absent` (the run
 * was not published, and the view says so), anything else is an `error` with a
 * Retry action. There is no pair to switch, so the resource has a single key.
 */

import { parseArbiterV2EvaluationData } from '#lib/data/validation.js';
import { fetchOptionalJSON } from '#lib/data/articleRepository.js';
import { ABSENT, createResource, type ResourceState } from '#lib/data/resource.svelte.js';
import {
	ARBITER_DEVELOPER,
	ARBITER_RECUSED_IDS,
	datasetIdsOf,
	modelDisplayName,
	recusedFor,
	type DeveloperId
} from '#lib/domain/sentimentContract.js';
import { ARBITER_BLIND_LABELS } from '#lib/types/data.js';
import type {
	ArbiterBlindLabel,
	ArbiterV2EvaluationData,
	ArbiterV2Judge,
	ArbiterV2Preference,
	DatasetId
} from '#lib/types/data.js';
import {
	ARBITER_V2_DIMENSIONS,
	blindLegend,
	buildArbiterV2Rows,
	resolvePreference,
	type ArbiterV2Dimension,
	type ArbiterV2LegendEntry,
	type ArbiterV2Row
} from '#lib/utils/arbiterV2.js';
// Leaf stores imported directly — going through './index' would be a cycle.
import { articleState, loadSpecificDataset } from './articles.svelte';

export {
	ARBITER_V2_DIMENSIONS,
	type ArbiterV2Dimension,
	type ArbiterV2LegendEntry,
	type ArbiterV2Row
};

// ============================================
// State
// ============================================

const arbiterV2Resource = createResource<'v2', ArbiterV2EvaluationData>(
	async (_key, fetchFunction) => {
		const data = await fetchOptionalJSON('/data/iwac_arbiter_evaluations_v2.json', fetchFunction);
		return data === ABSENT ? ABSENT : parseArbiterV2EvaluationData(data);
	}
);

const _evaluations = $derived(arbiterV2Resource.data('v2'));

/** Panel arbiter payload, or null until it is ready (or when it is absent). */
export const arbiterV2Evaluations = {
	get current() {
		return _evaluations;
	}
};

/** Load state of the panel arbiter file: `absent` means the run was not published. */
export const arbiterV2LoadState = {
	get current(): ResourceState<ArbiterV2EvaluationData> {
		return arbiterV2Resource.state('v2');
	}
};

// ============================================
// Statistics
// ============================================

export interface ArbiterV2ModelShare {
	modelId: DatasetId;
	/** The anonymised label this model was shown under. */
	label: ArbiterBlindLabel;
	name: string;
	/** Dimension-level verdicts naming this model, one per dimension. */
	dimensionWins: number;
	dimensionPercentage: number;
	/** Overall verdicts naming this model (1 per evaluated article). */
	overallWins: number;
	overallPercentage: number;
}

export interface ArbiterV2DimensionBreakdown {
	dimension: ArbiterV2Dimension;
	/** Model id → verdicts naming it on this dimension. */
	byModel: Record<string, number>;
	multiple: number;
	none: number;
}

export interface ArbiterV2Statistics {
	hasData: boolean;
	totalEvaluated: number;
	/** Dimension-level verdicts in total — one per dimension per evaluated article. */
	totalVerdicts: number;
	models: ArbiterV2ModelShare[];
	multiple: number;
	multiplePercentage: number;
	none: number;
	nonePercentage: number;
	overallMultiple: number;
	overallNone: number;
	dimensions: ArbiterV2DimensionBreakdown[];
	confidence: Record<'high' | 'medium' | 'low', number>;
	arbiterModel: string;
	eligibleArticles: number;
}

const EMPTY_STATISTICS: ArbiterV2Statistics = {
	hasData: false,
	totalEvaluated: 0,
	totalVerdicts: 0,
	models: [],
	multiple: 0,
	multiplePercentage: 0,
	none: 0,
	nonePercentage: 0,
	overallMultiple: 0,
	overallNone: 0,
	dimensions: ARBITER_V2_DIMENSIONS.map((dimension) => ({
		dimension,
		byModel: {},
		multiple: 0,
		none: 0
	})),
	confidence: { high: 0, medium: 0, low: 0 },
	arbiterModel: '',
	eligibleArticles: 0
};

function share(count: number, total: number): number {
	return total > 0 ? (count / total) * 100 : 0;
}

/**
 * Aggregate the panel verdicts, resolving every anonymised label back to a
 * model through the file's own permutation.
 *
 * Pure, and exported so tests exercise the exact function the view ships —
 * the label→model resolution is the one place a silent mis-attribution could
 * hide, and it is not visible in the rendered output.
 */
export function computeArbiterV2Statistics(
	data: ArbiterV2EvaluationData | null
): ArbiterV2Statistics {
	const evaluations = data?.evaluations ?? [];
	const metadata = data?.metadata;
	if (!metadata || evaluations.length === 0) return EMPTY_STATISTICS;

	const permutation = metadata.blind_permutation;
	// Plain object rather than a Map: this runs inside a `.svelte.ts` module, and
	// a Map here would be flagged as a candidate for SvelteMap even though it is
	// a local in a pure function that nothing reads reactively.
	const labelOf: Partial<Record<DatasetId, ArbiterBlindLabel>> = {};
	for (const label of ARBITER_BLIND_LABELS) {
		labelOf[permutation[label]] = label;
	}
	const modelIds = metadata.models;

	const zeroed = () => Object.fromEntries(modelIds.map((id) => [id, 0])) as Record<string, number>;
	const dimensionWins = zeroed();
	const overallWins = zeroed();
	const dimensions: ArbiterV2DimensionBreakdown[] = ARBITER_V2_DIMENSIONS.map((dimension) => ({
		dimension,
		byModel: zeroed(),
		multiple: 0,
		none: 0
	}));
	const confidence = { high: 0, medium: 0, low: 0 };
	let multiple = 0;
	let none = 0;
	let overallMultiple = 0;
	let overallNone = 0;

	const resolve = (preference: ArbiterV2Preference) => resolvePreference(data, preference);

	for (const evaluation of evaluations) {
		const arbiter = evaluation.arbiter;

		for (const breakdown of dimensions) {
			const preference = arbiter[breakdown.dimension]?.preferred;
			if (preference === undefined) continue;
			const modelId = resolve(preference);
			if (modelId && modelId in dimensionWins) {
				dimensionWins[modelId] += 1;
				breakdown.byModel[modelId] += 1;
			} else if (preference === 'multiple') {
				multiple += 1;
				breakdown.multiple += 1;
			} else if (preference === 'none') {
				none += 1;
				breakdown.none += 1;
			}
		}

		const winner = resolve(arbiter.overall_winner);
		if (winner && winner in overallWins) {
			overallWins[winner] += 1;
		} else if (arbiter.overall_winner === 'multiple') {
			overallMultiple += 1;
		} else {
			overallNone += 1;
		}

		if (arbiter.confidence_level in confidence) {
			confidence[arbiter.confidence_level] += 1;
		}
	}

	const totalVerdicts = modelIds.reduce((sum, id) => sum + dimensionWins[id], 0) + multiple + none;

	return {
		hasData: true,
		totalEvaluated: evaluations.length,
		totalVerdicts,
		models: modelIds.map((modelId) => ({
			modelId,
			label: labelOf[modelId] ?? 'a',
			name: metadata.model_names?.[modelId] ?? modelDisplayName(modelId, 'short'),
			dimensionWins: dimensionWins[modelId],
			dimensionPercentage: share(dimensionWins[modelId], totalVerdicts),
			overallWins: overallWins[modelId],
			overallPercentage: share(overallWins[modelId], evaluations.length)
		})),
		multiple,
		multiplePercentage: share(multiple, totalVerdicts),
		none,
		nonePercentage: share(none, totalVerdicts),
		overallMultiple,
		overallNone,
		dimensions,
		confidence,
		arbiterModel: metadata.arbiter_model,
		eligibleArticles: metadata.selection?.eligible_articles ?? 0
	};
}

/** Panel arbiter statistics for the loaded file. */
export const arbiterV2Statistics = {
	get current(): ArbiterV2Statistics {
		return computeArbiterV2Statistics(_evaluations);
	}
};

// ============================================
// Articles behind the verdicts
// ============================================

/**
 * Every verdict joined to its article and to the panel's ratings.
 *
 * Recomputed only when the arbiter file or a dataset lands: `articleState.datasets`
 * is replaced wholesale on each load, and the join reads nothing finer than
 * that. The rows hold the store's own `sentiment_analysis` objects, so the
 * justification prose appears in place once `loadJustifications` merges it —
 * the same property the comparison detail relies on.
 */
const _rows = $derived.by(() =>
	buildArbiterV2Rows(_evaluations, articleState.datasets, datasetIdsOf('v2'))
);

/** The arbitrated articles, in file order (widest disagreement first). */
export const arbiterV2Rows = {
	get current(): ArbiterV2Row[] {
		return _rows;
	}
};

/** The joined row for one article, if it was arbitrated. */
export function getArbiterV2RowForArticle(articleId: string | number): ArbiterV2Row | null {
	const id = String(articleId);
	return _rows.find((row) => row.articleId === id) ?? null;
}

/** Label → model, in label order, for the loaded file. */
export const arbiterV2Legend = {
	get current(): ArbiterV2LegendEntry[] {
		return blindLegend(_evaluations);
	}
};

/**
 * Make sure every panel model's scores are in the store.
 *
 * The arbiter view is entered in comparison mode, which loads only the pair's
 * two datasets; a verdict on five analyses needs all five. Background loads,
 * so the view keeps rendering the metadata it already has while the rest of
 * the panel arrives — the page-level spinner would otherwise replace the
 * whole view mid-read. Idempotent: `loadSpecificDataset` dedups in flight.
 */
export const loadArbiterV2Panel = async (fetchFunction: typeof fetch): Promise<void> => {
	await Promise.all(
		datasetIdsOf('v2').map((modelId) =>
			loadSpecificDataset(modelId, fetchFunction, { showLoading: false })
		)
	);
};

// ============================================
// Loading
// ============================================

/** Load the panel arbiter file. Idempotent; safe to call from any view. */
export const loadArbiterV2Evaluations = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	arbiterV2Resource.ensure('v2', fetchFunction);

/** Load the panel arbiter file again after a failure. */
export const retryArbiterV2Evaluations = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	arbiterV2Resource.retry('v2', fetchFunction);

// ============================================
// Second judge (optional, unpublished until it runs)
// ============================================

/**
 * Judges `arbiter-evaluation-v2-second-judge.py` can publish, by its judge id.
 * Only the default is requested: the others have no paid-call adapter yet.
 * The id names the file only; the panel the file must list is derived from
 * the developer it records, in `parseArbiterV2EvaluationData(…, 'second')`.
 */
export const SECOND_JUDGE_IDS = ['gemini-4-carbon'] as const;
export type SecondJudgeId = (typeof SECOND_JUDGE_IDS)[number];

/** The published filename for a second judge (`OUTPUT_TEMPLATE` in the script). */
export function secondJudgeFilename(judge: SecondJudgeId): string {
	return `/data/iwac_arbiter_evaluations_v2_${judge}.json`;
}

/**
 * A separate resource, keyed by judge, so the published Opus path above keeps
 * its single key, its filename and its parse exactly as they were. A 404 is
 * `absent`, the normal state until a run has been published.
 */
const secondJudgeResource = createResource<SecondJudgeId, ArbiterV2EvaluationData>(
	async (judge, fetchFunction) => {
		const data = await fetchOptionalJSON(secondJudgeFilename(judge), fetchFunction);
		return data === ABSENT ? ABSENT : parseArbiterV2EvaluationData(data, 'second');
	}
);

/** One state for the slot: the first file that loaded, else the most telling of the rest. */
const _secondJudgeState = $derived.by((): ResourceState<ArbiterV2EvaluationData> => {
	const states = SECOND_JUDGE_IDS.map((judge) => secondJudgeResource.state(judge));
	for (const status of ['ready', 'loading', 'error', 'idle'] as const) {
		const state = states.find((candidate) => candidate.status === status);
		if (state) return state;
	}
	return { status: 'absent' };
});

/** Request every second-judge file. Idempotent; a 404 is cached as absent. */
export const loadSecondJudges = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	Promise.all(
		SECOND_JUDGE_IDS.map((judge) => secondJudgeResource.ensure(judge, fetchFunction))
	).then(() => undefined);

const retrySecondJudges = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	Promise.all(
		SECOND_JUDGE_IDS.map((judge) => secondJudgeResource.retry(judge, fetchFunction))
	).then(() => undefined);

// ============================================
// One judge, whichever file it came from
// ============================================

/**
 * Everything a component needs to render one panel judge, read from that
 * judge's own file. The verdict panel, the match rates and the article table
 * take one of these instead of reaching for the published store, because the
 * two judges read different panels under different letters: a legend, a recusal
 * or a row taken from the other file would mis-attribute every verdict.
 */
export interface PanelJudge {
	readonly id: ArbiterV2Judge;
	readonly state: ResourceState<ArbiterV2EvaluationData>;
	readonly data: ArbiterV2EvaluationData | null;
	readonly statistics: ArbiterV2Statistics;
	readonly rows: ArbiterV2Row[];
	readonly legend: ArbiterV2LegendEntry[];
	/** The display name its file records; the published file records none. */
	readonly name: string | null;
	readonly developer: DeveloperId;
	/** Models of the generation withheld from it, derived from its developer. */
	readonly recusedIds: readonly DatasetId[];
	retry(fetchFunction?: typeof fetch): Promise<void>;
}

const _secondJudge = $derived(_secondJudgeState.status === 'ready' ? _secondJudgeState.data : null);
const _secondStatistics = $derived(computeArbiterV2Statistics(_secondJudge));
const _secondRows = $derived.by(() =>
	buildArbiterV2Rows(_secondJudge, articleState.datasets, datasetIdsOf('v2'))
);
const _secondLegend = $derived(blindLegend(_secondJudge));

/** The published arbiter, the one the contract names. */
export const publishedJudge: PanelJudge = {
	id: 'published',
	get state() {
		return arbiterV2LoadState.current;
	},
	get data() {
		return _evaluations;
	},
	get statistics() {
		return arbiterV2Statistics.current;
	},
	get rows() {
		return _rows;
	},
	get legend() {
		return arbiterV2Legend.current;
	},
	name: null,
	developer: ARBITER_DEVELOPER,
	recusedIds: ARBITER_RECUSED_IDS,
	retry: retryArbiterV2Evaluations
};

/** The second judge. Its `developer` is only meaningful once its file has loaded. */
export const secondJudge: PanelJudge = {
	id: 'second',
	get state() {
		return _secondJudgeState;
	},
	get data() {
		return _secondJudge;
	},
	get statistics() {
		return _secondStatistics;
	},
	get rows() {
		return _secondRows;
	},
	get legend() {
		return _secondLegend;
	},
	get name() {
		return _secondJudge?.metadata.arbiter_name ?? _secondJudge?.metadata.arbiter_model ?? null;
	},
	get developer() {
		// The parser has checked it against the contract's registry.
		return _secondJudge?.metadata.arbiter_developer as DeveloperId;
	},
	get recusedIds() {
		return _secondJudge ? recusedFor(_secondJudge.metadata.arbiter_developer as DeveloperId) : [];
	},
	retry: retrySecondJudges
};
