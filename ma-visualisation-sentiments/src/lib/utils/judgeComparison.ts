/**
 * Two panel judges set side by side; pure, no I/O.
 *
 * The browser's half of `data-preprocess/iwac_preprocess/judge_comparison.py`:
 * both languages read `data/judge-comparison-fixtures.json`, so the point
 * estimates here cannot drift from the ones the script logs after a run. The
 * bootstrap intervals use the same percentile rule and article resampling but
 * another random generator, so they match in method, not digit for digit.
 *
 * Judges are compared on their OWN ratings, never on `preferred` or
 * `overall_winner`: each reads a different panel under its own blind
 * permutation, so label "b" names a different model in each file.
 */

import {
	POLARITY_ORDER,
	POLARITY_VALENCE_BANDS,
	isPolarityValue,
	recusedFor,
	type DeveloperId
} from '#lib/domain/sentimentContract.js';
import type { ArbiterV2EvaluationData, DatasetId } from '#lib/types/data.js';
import {
	ARBITER_V2_DIMENSIONS,
	ordinalRank,
	valenceSide,
	type ArbiterV2Dimension,
	type ArbiterV2Row
} from '#lib/utils/arbiterV2.js';
import { cohensKappa, proportion, type Proportion } from '#lib/utils/stats.js';

// ============================================
// Agreement per dimension
// ============================================

export interface JudgeDimensionAgreement {
	dimension: ArbiterV2Dimension;
	/** Articles both judges rated on this dimension. */
	shared: number;
	/** Same label from both judges, over `shared`. */
	exact: Proportion;
	/** At most one step apart, over articles where both ratings sit on the scale. */
	withinOne: Proportion;
	/** Cohen's κ over `shared`, on labels; null when undefined. */
	kappa: number | null;
}

export interface JudgeComparison {
	/** Articles present in both files. */
	sharedArticles: number;
	dimensions: JudgeDimensionAgreement[];
}

/** Agreement between two panel arbiters on their own ratings, all three dimensions. */
export function compareJudges(
	first: ArbiterV2EvaluationData | null,
	second: ArbiterV2EvaluationData | null
): JudgeComparison {
	if (!first || !second) return { sharedArticles: 0, dimensions: [] };
	const secondById = new Map(
		second.evaluations.map((evaluation) => [String(evaluation.article_id), evaluation.arbiter])
	);
	const shared = first.evaluations.filter((evaluation) =>
		secondById.has(String(evaluation.article_id))
	);

	const dimensions = ARBITER_V2_DIMENSIONS.map((dimension): JudgeDimensionAgreement => {
		const pairs: Array<[string, string]> = [];
		let comparable = 0;
		let withinOne = 0;
		for (const evaluation of shared) {
			const a = evaluation.arbiter[dimension]?.score;
			const b = secondById.get(String(evaluation.article_id))?.[dimension]?.score;
			if (!a || !b) continue;
			// Subjectivity is a rank serialised as a string; compare it as a number.
			pairs.push(dimension === 'subjectivity' ? [String(Number(a)), String(Number(b))] : [a, b]);
			const rankA = ordinalRank(a, dimension);
			const rankB = ordinalRank(b, dimension);
			if (rankA !== null && rankB !== null) {
				comparable++;
				if (Math.abs(rankA - rankB) <= 1) withinOne++;
			}
		}
		const exact = pairs.filter(([a, b]) => a === b).length;
		return {
			dimension,
			shared: pairs.length,
			exact: proportion(exact, pairs.length),
			withinOne: proportion(withinOne, comparable),
			kappa: cohensKappa(pairs)
		};
	});

	return { sharedArticles: shared.length, dimensions };
}

// ============================================
// Polarity on the articles both judged
// ============================================

/** `article id -> polarity label`; null (or absent) is a rating that does not exist. */
export type PolarityById = Readonly<Record<string, string | null | undefined>>;

/** A rank that means "no rating": never compared, never a mismatch. */
const MISSING = -1;
/** Every polarity label: `Non applicable` (0) and the ranks 1–5. */
const LABELS = Object.keys(POLARITY_ORDER).length;

/**
 * Both judges' polarities and every model's, as rank columns over the articles
 * both judges rated, in id order. One shape for the point estimates and for
 * each bootstrap draw, which only changes the list of row indexes.
 */
export interface SharedPolarities {
	ids: string[];
	judges: readonly [Int8Array, Int8Array];
	models: ReadonlyMap<DatasetId, Int8Array>;
}

function rankOf(value: string | null | undefined): number {
	return isPolarityValue(value) ? POLARITY_ORDER[value] : MISSING;
}

export function sharedPolarities(
	first: PolarityById,
	second: PolarityById,
	ratings: Partial<Record<DatasetId, PolarityById>>
): SharedPolarities {
	const ids = Object.keys(first)
		.filter((id) => isPolarityValue(first[id]) && isPolarityValue(second[id]))
		.sort();
	const column = (values: PolarityById) => Int8Array.from(ids, (id) => rankOf(values[id]));
	return {
		ids,
		judges: [column(first), column(second)],
		models: new Map(
			(Object.entries(ratings) as [DatasetId, PolarityById][]).map(([id, values]) => [
				id,
				column(values)
			])
		)
	};
}

/** The same, from two judges' joined rows. Null until every listed model has loaded. */
export function sharedPolaritiesOf(
	first: readonly ArbiterV2Row[],
	second: readonly ArbiterV2Row[],
	modelIds: readonly DatasetId[]
): SharedPolarities | null {
	if (![...first, ...second].every((row) => modelIds.every((id) => id in row.analyses)))
		return null;
	const verdicts = (rows: readonly ArbiterV2Row[]): PolarityById =>
		Object.fromEntries(
			rows.map((row) => [row.articleId, row.evaluation.arbiter.polarity?.score ?? null])
		);
	const ratings = Object.fromEntries(
		modelIds.map((id) => [
			id,
			Object.fromEntries(first.map((row) => [row.articleId, row.analyses[id]?.polarite ?? null]))
		])
	) as Partial<Record<DatasetId, PolarityById>>;
	return sharedPolarities(verdicts(first), verdicts(second), ratings);
}

// ============================================
// Article bootstrap
// ============================================

/** As in the Python: 2,000 resamples of the shared articles, 95%, seeded. */
export const BOOTSTRAP_SAMPLES = 2000;
const BOOTSTRAP_SEED = 20261114;
const CONFIDENCE = 0.95;

/** A statistic with its bootstrap interval; all null where it is undefined. */
export interface Estimate {
	value: number | null;
	low: number | null;
	high: number | null;
}

/** mulberry32: a small seeded generator, so an interval is the same on every visit. */
function seededRandom(seed: number): () => number {
	let state = seed >>> 0;
	return () => {
		state = (state + 0x6d2b79f5) >>> 0;
		let mixed = Math.imul(state ^ (state >>> 15), state | 1);
		mixed ^= mixed + Math.imul(mixed ^ (mixed >>> 7), mixed | 61);
		return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
	};
}

/**
 * Point estimates over every article, with percentile intervals from
 * resampling the articles. A draw where a statistic is undefined is left out
 * of that statistic's distribution, as in `bootstrap_intervals`.
 */
function estimate<K extends string>(
	articles: number,
	statistics: (rows: ArrayLike<number>) => Record<K, number | null>,
	samples: number
): Record<K, Estimate> {
	const point = statistics(Array.from({ length: articles }, (_, index) => index));
	const keys = Object.keys(point) as K[];
	const draws = Object.fromEntries(keys.map((key) => [key, [] as number[]])) as Record<K, number[]>;
	if (articles > 0) {
		const random = seededRandom(BOOTSTRAP_SEED);
		const rows = new Int32Array(articles);
		for (let sample = 0; sample < samples; sample++) {
			for (let index = 0; index < articles; index++) rows[index] = Math.floor(random() * articles);
			const values = statistics(rows);
			for (const key of keys) {
				const value = values[key];
				if (value !== null) draws[key].push(value);
			}
		}
	}
	const tail = (1 - CONFIDENCE) / 2;
	return Object.fromEntries(
		keys.map((key) => {
			const values = draws[key].sort((a, b) => a - b);
			const last = values.length - 1;
			return [
				key,
				{
					value: point[key],
					low: values[Math.min(last, Math.floor(tail * values.length))] ?? null,
					high:
						values[Math.max(0, Math.min(last, Math.floor((1 - tail) * values.length) - 1))] ?? null
				}
			];
		})
	) as Record<K, Estimate>;
}

// ============================================
// Judge agreement on polarity
// ============================================

export interface PolarityAgreement {
	/** Articles both judges rated, `Non applicable` included. */
	articles: number;
	/** Same side of the neutral line, over articles both placed on the 1–5 scale. */
	sameSide: Proportion;
	/** Cohen's κ over every label. */
	kappa: Estimate;
	/** Quadratic-weighted κ over the applicable ranks. */
	weightedKappa: Estimate;
}

function sideOf(rank: number): number {
	if (rank >= POLARITY_VALENCE_BANDS.positiveMinimum) return 1;
	return rank <= POLARITY_VALENCE_BANDS.negativeMaximum ? -1 : 0;
}

/**
 * Cohen's κ from a table of label counts, over ranks `from`…`LABELS - 1`.
 * Quadratic weights are those of `kappaFromMatrix(…, 'quadratic')`.
 */
function kappaOf(counts: Int32Array, from: number, weighted: boolean): number | null {
	const span = (LABELS - 1 - from) ** 2;
	const weight = (a: number, b: number) => (weighted ? 1 - (a - b) ** 2 / span : Number(a === b));
	const rows = new Array<number>(LABELS).fill(0);
	const columns = new Array<number>(LABELS).fill(0);
	let n = 0;
	let observed = 0;
	for (let a = from; a < LABELS; a++) {
		for (let b = from; b < LABELS; b++) {
			const count = counts[a * LABELS + b];
			rows[a] += count;
			columns[b] += count;
			n += count;
			observed += count * weight(a, b);
		}
	}
	if (n === 0) return null;
	let expected = 0;
	for (let a = from; a < LABELS; a++)
		for (let b = from; b < LABELS; b++) expected += rows[a] * columns[b] * weight(a, b);
	const chance = expected / n ** 2;
	return chance >= 1 ? null : (observed / n - chance) / (1 - chance);
}

export function polarityAgreement(
	{ ids, judges: [first, second] }: SharedPolarities,
	samples = BOOTSTRAP_SAMPLES
): PolarityAgreement {
	let comparable = 0;
	let sameSide = 0;
	first.forEach((rank, index) => {
		const other = second[index];
		if (rank < 1 || other < 1) return;
		comparable++;
		if (sideOf(rank) === sideOf(other)) sameSide++;
	});
	const kappas = estimate(
		ids.length,
		(rows) => {
			const counts = new Int32Array(LABELS * LABELS);
			for (let index = 0; index < rows.length; index++)
				counts[first[rows[index]] * LABELS + second[rows[index]]]++;
			return { kappa: kappaOf(counts, 0, false), weightedKappa: kappaOf(counts, 1, true) };
		},
		samples
	);
	return { articles: ids.length, sameSide: proportion(sameSide, comparable), ...kappas };
}

// ============================================
// Each model against both judges
// ============================================

export interface JudgePairMatch {
	modelId: DatasetId;
	/** Share of the shared articles where the model's polarity is that judge's. */
	rates: readonly [Proportion, Proportion];
	/** Second judge's rate minus the first's, or null when either is undefined. */
	gap: number | null;
}

export function judgePairMatches({ judges, models }: SharedPolarities): JudgePairMatch[] {
	return [...models].map(([modelId, ranks]) => {
		const rate = (verdicts: Int8Array): Proportion => {
			let rated = 0;
			let matches = 0;
			ranks.forEach((rank, index) => {
				if (rank === MISSING) return;
				rated++;
				if (rank === verdicts[index]) matches++;
			});
			return proportion(matches, rated);
		};
		const rates = [rate(judges[0]), rate(judges[1])] as const;
		const [first, second] = rates.map((value) => value.share);
		return { modelId, rates, gap: first === null || second === null ? null : second - first };
	});
}

// ============================================
// Own-developer affinity
// ============================================

export interface JudgeAffinity {
	/** The judge's own developer's models: the ones withheld from it. */
	ownModels: DatasetId[];
	/** Its match rate with those models minus the other judge's. */
	ownGap: Estimate;
	/** The same difference over the models both judges read. */
	controlGap: Estimate;
	/** `ownGap − controlGap`: what is left once general agreement is taken out. */
	difference: Estimate;
	/** Where the difference's interval sits; `unclear` when it includes zero. */
	reading: 'above' | 'unclear' | 'below';
}

export interface OwnDeveloperAffinity {
	articles: number;
	/** The models both judges read. */
	controls: DatasetId[];
	/** In the order the judges were given. */
	judges: readonly [JudgeAffinity, JudgeAffinity];
}

function readingOf({ low, high }: Estimate): JudgeAffinity['reading'] {
	if (low !== null && low > 0) return 'above';
	if (high !== null && high < 0) return 'below';
	return 'unclear';
}

/**
 * Whether each judge agrees with its own developer's model more than the other
 * judge does, beyond its excess agreement with the models both read.
 *
 * Mirrors `own_developer_affinity`, whose docstring argues the caveat every
 * reader of this figure needs: the judge never read its own model while the
 * other one did, so if reading pulls a judge towards an analysis the estimate
 * is biased downwards — a positive value is not an artefact of exposure, and
 * one near zero rules nothing out. That direction is an assumption.
 */
export function ownDeveloperAffinity(
	{ ids, judges, models }: SharedPolarities,
	developers: readonly [DeveloperId, DeveloperId],
	samples = BOOTSTRAP_SAMPLES
): OwnDeveloperAffinity {
	if (developers[0] === developers[1])
		throw new Error('Two judges from one developer leave nothing to difference');
	const recused = developers.map((developer) => recusedFor(developer) as readonly DatasetId[]);
	const own = recused.map((list) => list.filter((id) => models.has(id)));
	const controls = [...models.keys()].filter((id) => !recused.some((list) => list.includes(id)));

	function statistics(rows: ArrayLike<number>) {
		const gaps = new Map<DatasetId, number | null>();
		for (const [id, ranks] of models) {
			let rated = 0;
			let difference = 0;
			for (let index = 0; index < rows.length; index++) {
				const row = rows[index];
				const rank = ranks[row];
				if (rank === MISSING) continue;
				rated++;
				difference += Number(rank === judges[0][row]) - Number(rank === judges[1][row]);
			}
			gaps.set(id, rated > 0 ? difference / rated : null);
		}
		const meanGap = (list: readonly DatasetId[]): number | null => {
			const values = list.map((id) => gaps.get(id) ?? null).filter((value) => value !== null);
			return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
		};
		const minus = (a: number | null, b: number | null) => (a === null || b === null ? null : a - b);
		// Gaps are first minus second; the second judge's are the negative.
		const flip = (value: number | null) => (value === null ? null : 0 - value);
		const control = meanGap(controls);
		const firstOwn = meanGap(own[0]);
		const secondOwn = flip(meanGap(own[1]));
		return {
			firstOwn,
			firstControl: control,
			firstDifference: minus(firstOwn, control),
			secondOwn,
			secondControl: flip(control),
			secondDifference: minus(secondOwn, flip(control))
		};
	}

	const result = estimate(ids.length, statistics, samples);
	return {
		articles: ids.length,
		controls,
		judges: [
			{
				ownModels: own[0],
				ownGap: result.firstOwn,
				controlGap: result.firstControl,
				difference: result.firstDifference,
				reading: readingOf(result.firstDifference)
			},
			{
				ownModels: own[1],
				ownGap: result.secondOwn,
				controlGap: result.secondControl,
				difference: result.secondDifference,
				reading: readingOf(result.secondDifference)
			}
		]
	};
}

// ============================================
// Where the judges part
// ============================================

export interface JudgeSplit {
	first: ArbiterV2Row;
	second: ArbiterV2Row;
	/** Steps between the two polarities, or null when one is `Non applicable`. */
	gap: number | null;
	/** One judge reads the coverage as positive, the other as negative. */
	opposite: boolean;
}

/** Shared articles whose two polarity ratings differ, widest gap first. */
export function judgeSplits(
	first: readonly ArbiterV2Row[],
	second: readonly ArbiterV2Row[]
): JudgeSplit[] {
	const secondById = new Map(second.map((row) => [row.articleId, row]));
	return first
		.flatMap((row): JudgeSplit[] => {
			const other = secondById.get(row.articleId);
			const a = row.evaluation.arbiter.polarity?.score;
			const b = other?.evaluation.arbiter.polarity?.score;
			if (!other || !a || !b || a === b) return [];
			const rankA = ordinalRank(a, 'polarity');
			const rankB = ordinalRank(b, 'polarity');
			const sides = [valenceSide(a), valenceSide(b)];
			return [
				{
					first: row,
					second: other,
					gap: rankA === null || rankB === null ? null : Math.abs(rankA - rankB),
					opposite: sides.includes('positive') && sides.includes('negative')
				}
			];
		})
		.sort((a, b) => (b.gap ?? 0) - (a.gap ?? 0));
}

// ============================================
// Whose side the judge took
// ============================================

export interface DissentOutcome {
	modelId: DatasetId;
	/** Reviewed articles where this model is alone on its side of the neutral line. */
	total: number;
	/** …as the only negative reading. */
	negative: number;
	/** …as the only positive reading. */
	positive: number;
	/** The judge's own polarity is on the lone model's side, over `total`. */
	upheld: Proportion;
	/** The judge answered neutral, or that the task does not apply. */
	neither: number;
	/** The judge's own polarity is on the other models' side. */
	against: number;
}

/**
 * For each model, the articles where it stands alone across the neutral line
 * and where the judge's own rating fell. `frameIds` is the panel whose
 * reversals selected the articles: for a second judge, the whole generation,
 * including the model withheld from it.
 *
 * Models that are never alone are left out, most frequent dissenter first.
 * Null until every listed model's ratings have loaded.
 */
export function dissentOutcomes(
	rows: readonly ArbiterV2Row[],
	frameIds: readonly DatasetId[]
): DissentOutcome[] | null {
	if (rows.length === 0 || !rows.every((row) => frameIds.every((id) => id in row.analyses)))
		return null;
	const tallies = new Map(
		frameIds.map((id) => [id, { negative: 0, positive: 0, upheld: 0, neither: 0, against: 0 }])
	);
	for (const row of rows) {
		const judge = valenceSide(row.evaluation.arbiter.polarity?.score);
		const sides = frameIds.map((id) => valenceSide(row.analyses[id]?.polarite));
		if (!sides.includes('positive') || !sides.includes('negative')) continue;
		for (const side of ['positive', 'negative'] as const) {
			const alone = frameIds.filter((_, index) => sides[index] === side);
			if (alone.length !== 1) continue;
			const tally = tallies.get(alone[0])!;
			tally[side]++;
			if (judge === null) tally.neither++;
			else if (judge === side) tally.upheld++;
			else tally.against++;
		}
	}
	return [...tallies]
		.map(([modelId, { negative, positive, upheld, neither, against }]) => {
			const total = negative + positive;
			return {
				modelId,
				total,
				negative,
				positive,
				upheld: proportion(upheld, total),
				neither,
				against
			};
		})
		.filter((outcome) => outcome.total > 0)
		.sort((a, b) => b.total - a.total);
}
