import contractV1 from '#lib/data/sentiment-v1.json';
import contractV2 from '#lib/data/sentiment-v2.json';

/**
 * Two analysis generations are published side by side. v2 is the showcased
 * analysis; v1 stays reachable as an archive so its URLs, figures and
 * citations keep resolving. A generation is never chosen explicitly — it is
 * derived from the selected dataset or pair id, which is why the ids of the
 * two generations must not overlap (asserted below).
 */
export const GENERATION_IDS = ['v1', 'v2'] as const;
export type GenerationId = (typeof GENERATION_IDS)[number];

/** The generation shown by default. */
export const CURRENT_GENERATION: GenerationId = 'v2';
/** The archived generation, reachable but deliberately not prominent. */
export const ARCHIVED_GENERATION: GenerationId = 'v1';

/** Stable v1 research contract. The JSON is also consumed by Python. */
export const SENTIMENT_CONTRACT = contractV1;
/** Generation-2 research contract. The JSON is also consumed by Python. */
export const SENTIMENT_CONTRACT_V2 = contractV2;

export const SENTIMENT_CONTRACTS = { v1: contractV1, v2: contractV2 } as const;

export type DatasetIdV1 = keyof typeof contractV1.models;
export type DatasetIdV2 = keyof typeof contractV2.models;
export type DatasetId = DatasetIdV1 | DatasetIdV2;

export const DATASET_IDS_V1 = Object.freeze(Object.keys(contractV1.models) as DatasetIdV1[]);
export const DATASET_IDS_V2 = Object.freeze(Object.keys(contractV2.models) as DatasetIdV2[]);
export const DATASET_IDS = Object.freeze([...DATASET_IDS_V1, ...DATASET_IDS_V2] as DatasetId[]);

export const MODEL_PAIR_IDS_V1 = ['chatgpt-gemini', 'chatgpt-mistral', 'gemini-mistral'] as const;
export const MODEL_PAIR_IDS_V2 = [
	'luna-mistral-small',
	'luna-deepseek',
	'luna-gemma',
	'luna-qwen',
	'luna-haiku',
	'mistral-small-deepseek',
	'mistral-small-gemma',
	'mistral-small-qwen',
	'mistral-small-haiku',
	'deepseek-gemma',
	'deepseek-qwen',
	'deepseek-haiku',
	'gemma-qwen',
	'gemma-haiku',
	'qwen-haiku'
] as const;
export type ModelPairV1 = (typeof MODEL_PAIR_IDS_V1)[number];
export type ModelPairV2 = (typeof MODEL_PAIR_IDS_V2)[number];
export type ModelPair = ModelPairV1 | ModelPairV2;
export const MODEL_PAIR_IDS = Object.freeze([
	...MODEL_PAIR_IDS_V1,
	...MODEL_PAIR_IDS_V2
] as ModelPair[]);

/**
 * Pair id → its two model ids.
 *
 * Read this map; never split a pair id on `-`. A v2 model id contains a hyphen
 * (`mistral-small`), so `mistral-small-deepseek` would split into a model that
 * does not exist. The v2 contract carries the members explicitly for exactly
 * this reason, and the invariant below keeps the two representations honest.
 */
const PAIR_MODELS = Object.freeze({
	'chatgpt-gemini': ['chatgpt', 'gemini'],
	'chatgpt-mistral': ['chatgpt', 'mistral'],
	'gemini-mistral': ['gemini', 'mistral'],
	...Object.fromEntries(contractV2.pairs.map((pair) => [pair.id, pair.models]))
} as Record<ModelPair, [DatasetId, DatasetId]>);

export type PolarityValue = keyof typeof contractV1.scales.polarity.scores;
export type CentralityValue = keyof typeof contractV1.scales.centrality.scores;
export type SubjectivityScore = 1 | 2 | 3 | 4 | 5;

export const POLARITY_ORDER = contractV1.scales.polarity.scores as Record<PolarityValue, number>;
export const CENTRALITY_ORDER = contractV1.scales.centrality.scores as Record<
	CentralityValue,
	number
>;

export const POLARITY_VALUES = Object.freeze(Object.keys(POLARITY_ORDER) as PolarityValue[]);
export const CENTRALITY_VALUES = Object.freeze(Object.keys(CENTRALITY_ORDER) as CentralityValue[]);
export const POLARITY_NON_COMPARABLE = new Set<PolarityValue>(
	contractV1.scales.polarity.nonComparable as PolarityValue[]
);
export const CENTRALITY_NON_COMPARABLE = new Set<CentralityValue>(
	contractV1.scales.centrality.nonComparable as CentralityValue[]
);

/**
 * The filter rail's bucket for a rating that was never produced: Qwen's 200
 * declined rows, the 50 articles no model annotates, and every null
 * subjectivity. A filter value, not a scale value — no model emits it and no
 * file stores it, which is what keeps it from ever colliding with the data.
 *
 * `Non applicable` is a verdict: the model read the article and found no
 * stance. This is the absence of a verdict. Folding the two together made the
 * "Not applicable" chip select both, and the table disagree with the charts,
 * which skip nulls. Follows the French-key convention so it can sit in
 * `polarities=` beside the real values.
 */
export const NOT_ANNOTATED = 'Non annoté';

/**
 * v2 stores subjectivity as an ordinal label upstream; the pipeline maps it to
 * the shared 1-5 rank so every numeric code path (kappa weighting, correlation,
 * map scales, filters) keeps working. Only the *display* text differs, and this
 * is where the v2 wording comes from.
 */
export const SUBJECTIVITY_LABELS_V2 = Object.freeze(
	Object.fromEntries(
		Object.entries(contractV2.scales.subjectivity.scores).map(([label, rank]) => [rank, label])
	) as Record<SubjectivityScore, string>
);

export const SIGNIFICANT_CONFLICT_THRESHOLD = contractV1.discrepancy.significantDimensionGap;
export const TOTAL_DISCREPANCY_MAXIMUM = contractV1.discrepancy.maximumTotal;
export const SIGNIFICANT_SPREAD_THRESHOLD = contractV2.discrepancy.threeWaySpread.significantSpread;

/**
 * The polarity ranks that count as "positive" and "negative" for the arbiter's
 * valence-flip rule.
 *
 * Deliberately separate from `SIGNIFICANT_SPREAD_THRESHOLD`: that one is what
 * the dashboard flags to a reader as a significant discrepancy, this one is what
 * was judged worth paying an arbiter to settle. On the 1-5 scale a spread of 3
 * already implies a flip, so the two rules only diverge below that — which is
 * exactly where the commonest flip of all lives, `Positif` against `Négatif`.
 */
export const POLARITY_VALENCE_BANDS = Object.freeze({
	positiveMinimum: contractV2.arbiter.eligibility.valenceFlip.positiveMinimum,
	negativeMaximum: contractV2.arbiter.eligibility.valenceFlip.negativeMaximum
});
export const JUSTIFICATION_SHARD_COUNT = contractV1.delivery.justificationShards;

/**
 * The shard holding an article's justification prose — the one shard the
 * browser fetches for a detail view.
 *
 * Must agree byte for byte with `justification_shard` in
 * `data-preprocess/iwac_preprocess/shards.py`, which places the rows and which
 * the validator checks every row against; `justification-shard-fixtures.json`
 * holds both languages to the same cases. Canonical decimal ids take the exact
 * decimal remainder, computed digit by digit so an id beyond 2^53 is not
 * rounded first. Anything else is hashed with 32-bit FNV-1a: the two
 * languages' number parsers disagree on signs, exponents, hex, underscores,
 * whitespace and non-ASCII digits, so neither parser is trusted with them.
 */
export function justificationShard(articleId: string | number): number {
	const text = String(articleId);
	if (/^[0-9]+$/.test(text)) {
		let remainder = 0;
		for (const digit of text)
			remainder = (remainder * 10 + Number(digit)) % JUSTIFICATION_SHARD_COUNT;
		return remainder;
	}
	let hash = 2166136261;
	for (const byte of new TextEncoder().encode(text)) {
		hash ^= byte;
		hash = Math.imul(hash, 16777619) >>> 0;
	}
	return hash % JUSTIFICATION_SHARD_COUNT;
}

export function isDatasetId(value: unknown): value is DatasetId {
	return typeof value === 'string' && DATASET_IDS.includes(value as DatasetId);
}

export function isModelPair(value: unknown): value is ModelPair {
	return typeof value === 'string' && MODEL_PAIR_IDS.includes(value as ModelPair);
}

export function isPolarityValue(value: unknown): value is PolarityValue {
	return typeof value === 'string' && POLARITY_VALUES.includes(value as PolarityValue);
}

export function isCentralityValue(value: unknown): value is CentralityValue {
	return typeof value === 'string' && CENTRALITY_VALUES.includes(value as CentralityValue);
}

export function isSubjectivityScore(value: unknown): value is SubjectivityScore {
	return Number.isInteger(value) && Number(value) >= 1 && Number(value) <= 5;
}

/** Which generation a dataset or pair id belongs to. */
export function generationOf(id: DatasetId | ModelPair): GenerationId {
	if (DATASET_IDS_V2.includes(id as DatasetIdV2)) return 'v2';
	if ((MODEL_PAIR_IDS_V2 as readonly string[]).includes(id)) return 'v2';
	return 'v1';
}

/** The dataset ids belonging to one generation, in contract order. */
export function datasetIdsOf(generation: GenerationId): readonly DatasetId[] {
	return generation === 'v2' ? DATASET_IDS_V2 : DATASET_IDS_V1;
}

/** The pair ids belonging to one generation, in contract order. */
export function pairIdsOf(generation: GenerationId): readonly ModelPair[] {
	return generation === 'v2' ? MODEL_PAIR_IDS_V2 : MODEL_PAIR_IDS_V1;
}

/** The two models a pair compares. */
export function getPairModels(pair: ModelPair): [DatasetId, DatasetId] {
	return PAIR_MODELS[pair];
}

/** The default dataset and pair for a generation. */
export function defaultDatasetOf(generation: GenerationId): DatasetId {
	return datasetIdsOf(generation)[0];
}

export function defaultPairOf(generation: GenerationId): ModelPair {
	return pairIdsOf(generation)[0];
}

/**
 * Which name to show for a model.
 *
 * - `long`: the contract's `displayName`, shared with Python and written into
 *   published metadata — it carries the release tag where one exists
 *   ("Mistral Small 4 (2603)"). For provenance, citations, methodology.
 * - `short`: the label the dashboard's chrome and charts use ("Mistral Small 4").
 */
export type ModelNameVariant = 'long' | 'short';

/**
 * The dashboard's short labels. A total record, so a model added to a contract
 * without one is a compile error; the long name stays in the JSON, where
 * Python reads it too.
 */
const MODEL_SHORT_NAMES: Readonly<Record<DatasetId, string>> = Object.freeze({
	chatgpt: 'ChatGPT',
	gemini: 'Gemini',
	mistral: 'Mistral',
	luna: 'GPT-5.6 Luna',
	'mistral-small': 'Mistral Small 4',
	deepseek: 'DeepSeek v4 Flash',
	gemma: 'Gemma 4 31B',
	qwen: 'Qwen3.8 27B',
	haiku: 'Claude Haiku 5.5'
});

/**
 * A model's display name — the one source every registry derives from.
 * Defaults to the contract's long name, which is what this function always
 * returned; the stores' `name` field and `getModelDisplayName` are the short one.
 */
export function modelDisplayName(id: DatasetId, variant: ModelNameVariant = 'long'): string {
	if (variant === 'short') return MODEL_SHORT_NAMES[id] ?? id;
	const models = SENTIMENT_CONTRACTS[generationOf(id)].models as Record<
		string,
		{ displayName: string }
	>;
	return models[id]?.displayName ?? id;
}

/**
 * Assert that a per-model registry covers every generation's ids exactly —
 * no model missing, none extra, none twice. The stores and the methodology
 * data call it at import time, so a panel change that forgets one fails the
 * first test that loads it instead of rendering a blank logo or a raw id.
 */
export function assertCoversDatasetIds(registry: string, ids: readonly string[]): void {
	const expected = [...DATASET_IDS].sort();
	const actual = [...ids].sort();
	if (expected.length !== actual.length || expected.some((id, index) => id !== actual[index])) {
		throw new Error(
			`${registry} must cover each generation's model ids exactly once: ` +
				`expected ${expected.join(', ')}; got ${actual.join(', ')}`
		);
	}
}

/** A developer id from the v2 contract's registry (`developers`). */
export type DeveloperId = keyof typeof contractV2.developers;
export const DEVELOPER_IDS = Object.freeze(Object.keys(contractV2.developers) as DeveloperId[]);

/**
 * The v2 models a judge from `developer` must never read, in contract order.
 *
 * Derived from the contract's `developer` fields under `arbiter.recusal.rule`,
 * never listed, so a second judge from another developer recuses its own
 * member without a contract edit. Mirrors `SentimentContract.recused_for`.
 */
export function recusedFor(developer: DeveloperId): readonly DatasetIdV2[] {
	return DATASET_IDS_V2.filter((id) => contractV2.models[id].developer === developer);
}

/** The v2 models a judge from `developer` reads, in contract order. */
export function arbiterPanelFor(developer: DeveloperId): readonly DatasetIdV2[] {
	const recused = recusedFor(developer);
	return DATASET_IDS_V2.filter((id) => !recused.includes(id));
}

/**
 * The v2 models the published panel arbiter reads, in contract order.
 *
 * Not the whole panel: a model from the judge's own developer is recused
 * (`arbiter.recusal` in the contract). Claude Haiku 5.5 and the judge, Claude
 * Opus 5, are both Anthropic's, and blind labels hide a name but not a house
 * style. Anything that asks what the arbiter was shown — the blind
 * permutation, why an article was selected — reads this list; anything that
 * asks how the panel rated an article reads `datasetIdsOf('v2')`.
 */
export const ARBITER_DEVELOPER = contractV2.arbiter.developer as DeveloperId;
export const ARBITER_RECUSED_IDS = Object.freeze([...recusedFor(ARBITER_DEVELOPER)]);
export const ARBITER_PANEL_IDS = Object.freeze([...arbiterPanelFor(ARBITER_DEVELOPER)]);

/** Whether the panel arbiter never saw this model's analyses. */
export function isArbiterRecused(id: DatasetId): boolean {
	return (ARBITER_RECUSED_IDS as readonly DatasetId[]).includes(id);
}

/** The exact model that produced an analysis, for methodology and citations. */
export function analysisModelName(id: DatasetId): string {
	const models = SENTIMENT_CONTRACTS[generationOf(id)].models as Record<
		string,
		{ analysisModel: string }
	>;
	return models[id]?.analysisModel ?? id;
}

// --- Import-time invariants --------------------------------------------------
// The hand-authored literal tuples give TypeScript exhaustive unions; the JSON
// gives Python and runtime code one shared source. These checks fail the build
// the moment the two disagree, which is cheaper than discovering it in data.

if (
	MODEL_PAIR_IDS_V1.length !== contractV1.pairs.length ||
	MODEL_PAIR_IDS_V1.some((pair) => !contractV1.pairs.includes(pair))
) {
	throw new Error('The TypeScript v1 pair union does not match sentiment-v1.json');
}

if (
	MODEL_PAIR_IDS_V2.length !== contractV2.pairs.length ||
	MODEL_PAIR_IDS_V2.some((pair) => !contractV2.pairs.some((entry) => entry.id === pair))
) {
	throw new Error('The TypeScript v2 pair union does not match sentiment-v2.json');
}

for (const [pair, models] of Object.entries(PAIR_MODELS)) {
	if (models.join('-') !== pair) {
		throw new Error(`Pair ${pair} does not match its members ${models.join(', ')}`);
	}
	if (!models.every((model) => DATASET_IDS.includes(model))) {
		throw new Error(`Pair ${pair} names a model that no contract declares`);
	}
	if (new Set(models.map(generationOf)).size !== 1) {
		throw new Error(`Pair ${pair} mixes analysis generations`);
	}
}

// A developer outside the registry would match no member and recuse nobody,
// silently letting a judge read its own model.
if (contractV2.arbiter.recusal.rule !== 'same-developer') {
	throw new Error(`Unknown v2 recusal rule ${contractV2.arbiter.recusal.rule}`);
}
if (!DEVELOPER_IDS.includes(ARBITER_DEVELOPER)) {
	throw new Error('The v2 arbiter names a developer the contract does not register');
}
if (
	!DATASET_IDS_V2.every((id) =>
		DEVELOPER_IDS.includes(contractV2.models[id].developer as DeveloperId)
	)
) {
	throw new Error('A v2 model names a developer the contract does not register');
}
if (ARBITER_PANEL_IDS.length < 2) {
	throw new Error('The v2 arbiter needs at least two unrecused models');
}

// The contracts name the comparison rules that `derivations.ts` implements; a
// contract that names another rule would otherwise be silently ignored.
for (const contract of Object.values(SENTIMENT_CONTRACTS)) {
	const { missingSubjectivity, nonComparableAnalysis } = contract.discrepancy;
	if (missingSubjectivity !== 'skip-dimension' || nonComparableAnalysis !== 'exclude-row') {
		throw new Error(
			`Unimplemented discrepancy rule in the ${contract.analysisVersion} contract: ` +
				`${missingSubjectivity} / ${nonComparableAnalysis}`
		);
	}
}

assertCoversDatasetIds('MODEL_SHORT_NAMES', Object.keys(MODEL_SHORT_NAMES));

// Ids must not collide, because the generation is derived from them.
if (new Set(DATASET_IDS).size !== DATASET_IDS.length) {
	throw new Error('Dataset ids collide across analysis generations');
}
if (new Set(MODEL_PAIR_IDS).size !== MODEL_PAIR_IDS.length) {
	throw new Error('Model pair ids collide across analysis generations');
}

// The generations share the polarity and centrality scales; the shared ordering
// constants above are read from v1 and applied to both.
if (
	JSON.stringify(contractV2.scales.polarity) !== JSON.stringify(contractV1.scales.polarity) ||
	JSON.stringify(contractV2.scales.centrality) !== JSON.stringify(contractV1.scales.centrality)
) {
	throw new Error('The v2 polarity/centrality scales have diverged from v1');
}

if (contractV2.delivery.justificationShards !== contractV1.delivery.justificationShards) {
	throw new Error('Both generations must use the same justification shard count');
}

// SIGNIFICANT_CONFLICT_THRESHOLD and TOTAL_DISCREPANCY_MAXIMUM are read from v1
// and applied to both generations' pairs, while Python reads each contract's
// own values. Hold them equal here rather than rely on the v2 fixtures noticing.
if (
	contractV2.discrepancy.significantDimensionGap !==
		contractV1.discrepancy.significantDimensionGap ||
	contractV2.discrepancy.maximumTotal !== contractV1.discrepancy.maximumTotal
) {
	throw new Error('The v2 pairwise discrepancy thresholds have diverged from v1');
}
