import type { ReadonlyURLSearchParams } from '$app/state';
import type { ViewId } from '#lib/types/data.js';
import { GENERATION_IDS, datasetIdsOf } from '#lib/domain/sentimentContract.js';

const PANEL_SIZES = GENERATION_IDS.map((generation) => datasetIdsOf(generation).length);

interface Option<T extends string | number | boolean> {
	views: readonly ViewId[];
	default: T;
	parse: (value: string) => T | undefined;
}

function choice<const T extends string>(
	views: ViewId[],
	value: T,
	values: readonly T[]
): Option<T> {
	return {
		views,
		default: value,
		parse: (raw) => (values.includes(raw as T) ? (raw as T) : undefined)
	};
}

function integer(views: ViewId[], value: number, min: number, max: number): Option<number> {
	return {
		views,
		default: value,
		parse: (raw) =>
			/^\d+$/.test(raw) && Number(raw) >= min && Number(raw) <= max ? Number(raw) : undefined
	};
}

/** Every explicit view control has a stable name, default and validation boundary. */
export const VIEW_OPTIONS = {
	reasoning: {
		views: ['comparison', 'arbiter'],
		default: false,
		parse: (raw: string) => (raw === 'true' ? true : raw === 'false' ? false : undefined)
	} as Option<boolean>,
	arbiterSummary: {
		views: ['comparison'],
		default: false,
		parse: (raw: string) => (raw === 'true' ? true : raw === 'false' ? false : undefined)
	} as Option<boolean>,
	polarityChart: choice(['charts'], 'bar', ['bar', 'pie']),
	polarityGrouping: choice(['charts'], 'global', ['global', 'journal']),
	subjectivityChart: choice(['charts'], 'bar', ['bar', 'pie']),
	subjectivityGrouping: choice(['charts'], 'global', ['global', 'journal']),
	// The centrality distribution card was added later; same controls, same defaults.
	centralityChart: choice(['charts'], 'bar', ['bar', 'pie']),
	centralityGrouping: choice(['charts'], 'global', ['global', 'journal']),
	polarityTrend: choice(['trends'], 'count', ['count', 'share']),
	subjectivityTrend: choice(['trends'], 'count', ['count', 'share']),
	volumeChart: choice(['volume'], 'area', ['area', 'line']),
	seasonalityChart: choice(['seasonality'], 'polar', ['polar', 'bar']),
	// Which mean the bar layout draws under the volume; centrality was the only one.
	seasonalityMeasure: choice(['seasonality'], 'centrality', ['centrality', 'polarity']),
	// Added later: `bar` is the original grouped counts.
	correlationChart: choice(['correlation'], 'bar', ['bar', 'heatmap']),
	// The share measures were added after the mean ones; `polarity` stays the default.
	rankingMeasure: choice(['ranking'], 'polarity', [
		'polarity',
		'subjectivity',
		'centrality',
		'positive',
		'negative',
		'net'
	]),
	subjectMeasure: choice(['subjects'], 'polarity', [
		'polarity',
		'subjectivity',
		'centrality',
		'positive',
		'negative',
		'net'
	]),
	subjectOrder: choice(['subjects'], 'mean', ['mean', 'spread', 'count']),
	subjectRows: choice(['subjects'], '30', ['30', 'all']),
	subjectMinCount: integer(['subjects'], 150, 30, 5000),
	mapDimension: choice(['map'], 'polarity', ['polarity', 'subjectivity', 'centrality']),
	placeId: integer(['map'], 0, 0, Number.MAX_SAFE_INTEGER),
	breakdown: choice(['comparison'], 'decade', ['decade', 'country']),
	dissent: choice(['agreement'], 'stacked', ['stacked', 'ternary']),
	agreementMetric: choice(['agreement'], 'exact', ['exact', 'kappa', 'weighted']),
	patternKind: choice(['agreement'], 'all', ['all', 'unanimous', 'lone', 'split']),
	patternLimit: choice(['agreement'], '10', ['10', '25', '50', 'all']),
	labelPattern: {
		views: ['agreement'],
		default: '',
		// One rank per model, so a pattern is as long as some generation's panel.
		// Read from the contracts: a literal list of sizes went stale when the
		// panel grew, and silently dropped every shared six-model pattern.
		parse: (raw: string) =>
			raw === '' || (/^[0-5](?:-[0-5])+$/.test(raw) && PANEL_SIZES.includes(raw.split('-').length))
				? raw
				: undefined
	} as Option<string>,
	patternArticles: integer(['agreement'], 25, 25, 1_000_000),
	heatmapMinCount: integer(['heatmap'], 0, 0, 1000),
	historyMeasure: choice(['trends'], 'negative', ['negative', 'central', 'subjective']),
	historyPeriod: choice(['trends'], 'decade', ['year', 'decade']),
	historyFacet: choice(['trends'], 'all', ['all', 'country', 'journal']),
	historyCohort: choice(['trends'], 'common', ['common', 'available']),
	historyMinCount: integer(['trends'], 5, 1, 1000),
	// Panel-level series beside the per-model lines; `none` is the chart as it was.
	historyPanel: choice(['trends'], 'none', ['none', 'majority', 'any']),
	historyPage: integer(['trends'], 1, 1, 1000),
	newspaperPeriod: choice(['volume'], 'year', ['year', 'decade']),
	newspaperOrder: choice(['volume'], 'count', ['count', 'name']),
	newspaperPage: integer(['volume'], 1, 1, 1000),
	category: choice(['extremes'], 'polarity_very_negative', [
		'polarity_very_negative',
		'polarity_very_positive',
		'subjectivity_extreme_high',
		'subjectivity_extreme_low',
		'centrality_very_central',
		'centrality_not_central'
	]),
	keywordType: choice(['extremes'], 'subject', ['subject', 'spatial']),
	topN: integer(['extremes'], 10, 5, 25),
	// Added later: `count` is the original raw-frequency ranking.
	keywordRanking: choice(['extremes'], 'count', ['count', 'distinctive']),
	scanPage: integer([], 1, 1, 100_000),
	mapCamera: {
		views: ['map'],
		default: '',
		parse: (raw: string) => {
			if (!/^-?\d+(\.\d+)?,-?\d+(\.\d+)?,\d+(\.\d+)?$/.test(raw)) return undefined;
			const [lng, lat, zoom] = raw.split(',').map(Number);
			return Math.abs(lng) <= 180 && Math.abs(lat) <= 85 && zoom >= 0.6 && zoom <= 9
				? raw
				: undefined;
		}
	} as Option<string>,
	arbiterDimension: choice(['arbiter'], 'all', ['all', 'polarity', 'subjectivity', 'centrality']),
	tableSort: choice(['table'], 'titre', [
		'titre',
		'journal',
		'date',
		'centralite',
		'polarite',
		'subjectivite'
	]),
	tableOrder: choice(['table'], 'asc', ['asc', 'desc']),
	tablePage: integer(['table'], 1, 1, 1_000_000),
	tableSize: choice(['table'], '50', ['25', '50', '100', '200']),
	// Title search in the article table; empty is "no search". Bounded so a URL
	// cannot carry an arbitrarily long query into every share link.
	tableSearch: {
		views: ['table'],
		default: '',
		parse: (raw: string) => (raw.length <= 200 ? raw : undefined)
	} as Option<string>,
	comparisonSort: choice(['comparison'], 'discrepancy', ['discrepancy', 'date', 'title']),
	comparisonOrder: choice(['comparison'], 'desc', ['asc', 'desc']),
	comparisonPage: integer(['comparison'], 1, 1, 1_000_000),
	comparisonSize: choice(['comparison'], '25', ['10', '25', '50', '100']),
	comparisonLayout: choice(['comparison'], 'table', ['table', 'cards']),
	arbiterSort: choice(['arbiter'], 'date', ['title', 'date', 'verdict', 'confidence']),
	arbiterOrder: choice(['arbiter'], 'desc', ['asc', 'desc']),
	arbiterPage: integer(['arbiter'], 1, 1, 1_000_000),
	arbiterSize: choice(['arbiter'], '25', ['10', '25', '50', '100']),
	arbiterLayout: choice(['arbiter'], 'table', ['table', 'cards']),
	// Added later: `published` is the view as it was before a second judge.
	panelJudge: choice(['arbiter'], 'published', ['published', 'second', 'compare']),
	panelSort: choice(['arbiter'], 'spread', ['spread', 'date', 'title', 'verdict', 'confidence']),
	panelOrder: choice(['arbiter'], 'desc', ['asc', 'desc']),
	panelPage: integer(['arbiter'], 1, 1, 1_000_000),
	panelSize: choice(['arbiter'], '25', ['10', '25', '50', '100']),
	prompt: {
		views: [],
		default: false,
		parse: (raw: string) => (raw === 'true' ? true : raw === 'false' ? false : undefined)
	} as Option<boolean>
};

export type ViewOptions = { [K in keyof typeof VIEW_OPTIONS]: (typeof VIEW_OPTIONS)[K]['default'] };
export type ViewOptionKey = keyof ViewOptions;
export const VIEW_OPTION_KEYS = Object.keys(VIEW_OPTIONS) as ViewOptionKey[];

export function defaultViewOptions(): ViewOptions {
	return Object.fromEntries(
		VIEW_OPTION_KEYS.map((key) => [key, VIEW_OPTIONS[key].default])
	) as ViewOptions;
}

export const viewOptionsState = $state(defaultViewOptions());

export function optionApplies(key: ViewOptionKey, view: ViewId | undefined): boolean {
	const views = VIEW_OPTIONS[key].views;
	return views.length === 0 || (view !== undefined && views.includes(view));
}

export function parseViewOptions(
	params: ReadonlyURLSearchParams,
	view: ViewId | undefined
): Partial<ViewOptions> {
	const entries = VIEW_OPTION_KEYS.flatMap((key) => {
		const raw = params.get(key);
		const value = raw === null ? undefined : VIEW_OPTIONS[key].parse(raw);
		return value !== undefined && optionApplies(key, view) ? [[key, value]] : [];
	});
	return Object.fromEntries(entries);
}

/** Selection remains an ID while its asynchronously loaded analysis is pending. */
export const arbiterSelectionState = $state({ articleId: null as string | null });

export function paginationURLState(prefix: 'table' | 'comparison' | 'arbiter' | 'panel') {
	const pageKey = `${prefix}Page` as const;
	const sizeKey = `${prefix}Size` as const;
	return {
		get currentPage() {
			return viewOptionsState[pageKey];
		},
		set currentPage(value: number) {
			viewOptionsState[pageKey] = value;
		},
		get itemsPerPage() {
			return Number(viewOptionsState[sizeKey]);
		},
		set itemsPerPage(value: number) {
			const parsed = VIEW_OPTIONS[sizeKey].parse(String(value));
			if (parsed !== undefined) Object.assign(viewOptionsState, { [sizeKey]: parsed });
		}
	};
}
