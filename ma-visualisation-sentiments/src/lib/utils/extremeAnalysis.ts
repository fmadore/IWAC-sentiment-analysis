import { fetchDataFile } from '#lib/data/fetchData.js';
/**
 * Utility functions for extreme analysis data management
 */

import type { DatasetId } from '#lib/types/data.js';
import { polarityColors, subjectivityColors, centralityColors } from './chartTheme';
import type {
	ExtremeAnalysisData,
	ExtremeCategoryConfig,
	ExtremeCategory,
	ExtremeCategoryAnalysis,
	ExtremeStatistics,
	ExtremeArticle
} from '#lib/types/extremeAnalysis.js';

/**
 * On-disk shape of the extreme-analysis files: article payloads are stored
 * once in `articles_index` and categories reference them by id, because an
 * article can appear in several categories (the denormalized form duplicated
 * ~7MB per file). The app-facing `ExtremeAnalysisData` shape (with embedded
 * `articles` arrays) is reconstructed at load time so nothing downstream
 * changes.
 */
interface RawExtremeCategoryAnalysis extends Omit<ExtremeCategoryAnalysis, 'articles'> {
	article_ids: string[];
}

interface RawExtremeAnalysisData extends Omit<ExtremeAnalysisData, 'analysis'> {
	articles_index: Record<string, ExtremeArticle>;
	analysis: Record<ExtremeCategory, RawExtremeCategoryAnalysis>;
}

const EXTREME_CATEGORIES: ExtremeCategory[] = [
	'subjectivity_extreme_high',
	'subjectivity_extreme_low',
	'polarity_very_negative',
	'polarity_very_positive',
	'centrality_very_central',
	'centrality_not_central'
];

function validateRawExtremeAnalysis(
	raw: unknown,
	expectedModel?: DatasetId
): RawExtremeAnalysisData {
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
		throw new Error('Extreme-analysis file must be an object');
	}
	const candidate = raw as Partial<RawExtremeAnalysisData>;
	if (expectedModel && candidate.model !== expectedModel) {
		throw new Error(`Extreme-analysis file model must be ${expectedModel}`);
	}
	if (
		!candidate.articles_index ||
		!candidate.analysis ||
		!candidate.statistics ||
		!candidate.facets
	) {
		throw new Error('Extreme-analysis file is missing a required section');
	}
	for (const category of EXTREME_CATEGORIES) {
		const entry = candidate.analysis[category];
		if (!entry || !Array.isArray(entry.article_ids)) {
			throw new Error(`Extreme-analysis category ${category} is missing article_ids`);
		}
		for (const articleId of entry.article_ids) {
			if (!candidate.articles_index[articleId]) {
				throw new Error(
					`Extreme-analysis category ${category} references unknown article ${articleId}`
				);
			}
		}
	}
	return candidate as RawExtremeAnalysisData;
}

/** Rebuild the in-memory shape from the normalized on-disk file (exported for tests). */
export function denormalizeExtremeAnalysis(
	rawData: RawExtremeAnalysisData,
	expectedModel?: DatasetId
): ExtremeAnalysisData {
	const raw = validateRawExtremeAnalysis(rawData, expectedModel);
	const index = raw.articles_index ?? {};
	const analysis = {} as ExtremeAnalysisData['analysis'];
	for (const key of Object.keys(raw.analysis) as ExtremeCategory[]) {
		const { article_ids, ...rest } = raw.analysis[key];
		const articles = (article_ids ?? []).map((id) => index[id]).filter(Boolean);
		// The file's `subject` / `spatial` maps keep only each category's top 50
		// keywords, so a keyword outside one pole's top 50 read as zero
		// occurrences there and its distinctiveness was inflated (Luna,
		// Intégrisme: 154 high-subjectivity articles against 97 low, scored as
		// 154 against 0). Every article record carries its full keyword lists,
		// so the full counts are recovered here, for both generations, without
		// touching the frozen files. They equal the exporter's counts
		// (`Counter.update` over each article's list) wherever both exist.
		analysis[key] = { ...rest, ...countKeywords(articles), articles };
	}
	return { model: raw.model, analysis, statistics: raw.statistics, facets: raw.facets };
}

/**
 * Load extreme analysis data for a specific model
 */
export async function loadExtremeAnalysisData(
	model: DatasetId,
	fetchFunction: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>
): Promise<ExtremeAnalysisData> {
	const filePath = `/data/iwac_extreme_analysis_${model}.json`;
	const response = await fetchDataFile(filePath, fetchFunction);
	if (!response.ok) {
		throw new Error(`Failed to load extreme analysis data for ${model}: ${response.statusText}`);
	}
	return denormalizeExtremeAnalysis(await response.json(), model);
}

/**
 * Configuration for extreme categories with display properties.
 * Colours are read from `chartTheme.ts`, which is the one place the OKLCH ramps
 * in app.css are translated to the hex ECharts/zrender can parse. They used to
 * be a second set of hex literals repeating those same values — a fifth copy of
 * the sentiment palette, and the only one with nothing keeping it in step.
 */
const ramp = (from: string, to: string) => `linear-gradient(135deg, ${from} 0%, ${to} 100%)`;

export const extremeCategoryConfigs: ExtremeCategoryConfig[] = [
	{
		id: 'subjectivity_extreme_high',
		labelKey: 'extremeAnalysis.categories.subjectivityHigh',
		color: subjectivityColors[5], // warm, loud
		gradient: ramp(subjectivityColors[5], subjectivityColors[4])
	},
	{
		id: 'subjectivity_extreme_low',
		labelKey: 'extremeAnalysis.categories.subjectivityLow',
		color: subjectivityColors[1], // cool, calm
		gradient: ramp(subjectivityColors[1], subjectivityColors[2])
	},
	{
		id: 'polarity_very_negative',
		labelKey: 'extremeAnalysis.categories.polarityNegative',
		color: polarityColors['Très négatif'],
		gradient: ramp(polarityColors['Très négatif'], polarityColors['Négatif'])
	},
	{
		id: 'polarity_very_positive',
		labelKey: 'extremeAnalysis.categories.polarityPositive',
		color: polarityColors['Très positif'],
		gradient: ramp(polarityColors['Très positif'], polarityColors['Positif'])
	},
	{
		id: 'centrality_very_central',
		labelKey: 'extremeAnalysis.categories.centralityHigh',
		color: centralityColors['Très central'], // bright amber
		gradient: ramp(centralityColors['Très central'], centralityColors['Central'])
	},
	{
		id: 'centrality_not_central',
		labelKey: 'extremeAnalysis.categories.centralityLow',
		color: centralityColors['Non abordé'], // dark neutral
		gradient: ramp(centralityColors['Non abordé'], centralityColors['Marginal'])
	}
];

/**
 * Get configuration for a specific extreme category
 */
export function getExtremeCategoryConfig(
	categoryId: ExtremeCategory
): ExtremeCategoryConfig | undefined {
	return extremeCategoryConfigs.find((config) => config.id === categoryId);
}

/**
 * Get top N entries from a keyword frequency object
 */
export function getTopKeywords(
	keywords: Record<string, number>,
	limit: number = 10
): Array<{ keyword: string; count: number }> {
	return Object.entries(keywords)
		.sort(([, a], [, b]) => b - a)
		.slice(0, limit)
		.map(([keyword, count]) => ({ keyword, count }));
}

/**
 * Each category's opposite pole on the same scale. The "distinctive" ranking
 * contrasts a category with this pole rather than with "everything else":
 * the payload indexes only articles that fall in at least one category, so a
 * complement drawn from it would be a biased slice of the corpus, while both
 * poles of a scale are present in full.
 */
export const OPPOSITE_CATEGORY: Record<ExtremeCategory, ExtremeCategory> = {
	subjectivity_extreme_high: 'subjectivity_extreme_low',
	subjectivity_extreme_low: 'subjectivity_extreme_high',
	polarity_very_negative: 'polarity_very_positive',
	polarity_very_positive: 'polarity_very_negative',
	centrality_very_central: 'centrality_not_central',
	centrality_not_central: 'centrality_very_central'
};

export interface DistinctiveKeyword {
	keyword: string;
	/** Articles in the target category carrying the keyword. */
	count: number;
	/** Articles in the opposite category carrying it. */
	contrastCount: number;
	/** Log-odds ratio z-score; positive means over-represented in the target. */
	score: number;
}

/**
 * Keywords that distinguish `target` from `contrast`: the weighted log-odds
 * ratio with an informative Dirichlet prior (Monroe, Colaresi & Quinn 2008,
 * "Fightin' Words"), the prior being the two groups' pooled frequencies. Raw
 * counts rank the same handful of corpus-wide subjects first in every
 * category (eight of the top ten overlap between high and low subjectivity);
 * the z-score asks which keywords are over-represented on this side, and the
 * prior shrinks rare keywords so a word seen twice cannot top the list.
 *
 * Only keywords seen at least `minCount` times in the target and with a
 * positive score are returned, ranked by score.
 */
export function getDistinctiveKeywords(
	target: Record<string, number>,
	contrast: Record<string, number>,
	limit: number = 10,
	minCount: number = 5
): DistinctiveKeyword[] {
	const sum = (counts: Record<string, number>) =>
		Object.values(counts).reduce((total, value) => total + value, 0);
	const nTarget = sum(target);
	const nContrast = sum(contrast);
	if (nTarget === 0 || nContrast === 0) return [];

	const vocabulary = new Set([...Object.keys(target), ...Object.keys(contrast)]);
	// Prior: pooled counts. alpha0 = the pooled total, the usual choice when
	// the background is the union of the two groups.
	const alpha0 = nTarget + nContrast;
	const results: DistinctiveKeyword[] = [];
	for (const keyword of vocabulary) {
		const yTarget = target[keyword] ?? 0;
		if (yTarget < minCount) continue;
		const yContrast = contrast[keyword] ?? 0;
		const alpha = yTarget + yContrast;
		const logOdds = (y: number, n: number) => Math.log((y + alpha) / (n + alpha0 - y - alpha));
		const delta = logOdds(yTarget, nTarget) - logOdds(yContrast, nContrast);
		const variance = 1 / (yTarget + alpha) + 1 / (yContrast + alpha);
		const score = delta / Math.sqrt(variance);
		if (score > 0) results.push({ keyword, count: yTarget, contrastCount: yContrast, score });
	}
	return results.sort((a, b) => b.score - a.score).slice(0, limit);
}

/**
 * Filter extreme analysis data based on country and journal filters
 */
export function filterExtremeAnalysisData(
	data: ExtremeAnalysisData | null,
	countryFilters: string[],
	journalFilters: string[]
): ExtremeAnalysisData | null {
	if (!data) return null;

	// If no filters are applied, return the original data
	if (countryFilters.length === 0 && journalFilters.length === 0) {
		return data;
	}

	// Create a new filtered analysis data structure
	const filteredData: ExtremeAnalysisData = {
		model: data.model,
		analysis: {} as ExtremeAnalysisData['analysis'],
		statistics: { ...data.statistics },
		facets: { ...data.facets }
	};

	// Filter each category
	Object.entries(data.analysis).forEach(([categoryKey, categoryData]) => {
		const filteredCategoryData = filterCategoryAnalysis(
			categoryData,
			countryFilters,
			journalFilters
		);
		filteredData.analysis[categoryKey as ExtremeCategory] = filteredCategoryData;
	});

	// Update global statistics based on filtered data
	filteredData.statistics = calculateFilteredStatistics(
		filteredData.analysis,
		filteredCorpusSize(data, countryFilters, journalFilters)
	);

	return filteredData;
}

/**
 * How many articles carry each subject and spatial keyword. A record can list
 * the same keyword twice (Ahmadiyya: 338 entries, 249 articles), so each
 * article counts once per keyword.
 */
export function countKeywords(articles: readonly ExtremeArticle[]): {
	subject: Record<string, number>;
	spatial: Record<string, number>;
} {
	const subject: Record<string, number> = {};
	const spatial: Record<string, number> = {};
	for (const article of articles) {
		for (const keyword of new Set(article.subject_keywords ?? [])) {
			subject[keyword] = (subject[keyword] ?? 0) + 1;
		}
		for (const keyword of new Set(article.spatial_keywords ?? [])) {
			spatial[keyword] = (spatial[keyword] ?? 0) + 1;
		}
	}
	return { subject, spatial };
}

/**
 * Size of the corpus a filter selects: the denominator of every category
 * share, so a share means "category size over the selected corpus" with and
 * without a filter. The payload indexes only articles that fall in at least
 * one category, so counting distinct indexed articles gives a different,
 * smaller denominator; the per-country and per-newspaper totals in `facets`
 * are counted over the whole corpus.
 *
 * - No filter: the whole corpus (`statistics.total_articles`).
 * - Countries only: the sum of those countries' corpus totals.
 * - Newspapers only: the sum of those newspapers' corpus totals.
 * - Both: the facets do not cross the two, so each newspaper is assigned to
 *   its country from the indexed article records and only newspapers
 *   published in a selected country are summed. Every shipped newspaper
 *   appears under exactly one country, so this is exact. A selected
 *   newspaper with no indexed article (country unknown) is left out: it
 *   contributes nothing to any category either. A newspaper seen under
 *   several countries cannot be split, so its whole total counts when any of
 *   them is selected, which can only understate the shares.
 */
export function filteredCorpusSize(
	data: ExtremeAnalysisData,
	countryFilters: readonly string[],
	journalFilters: readonly string[]
): number {
	const sumOf = (facet: Record<string, number>, keys: readonly string[]) =>
		[...new Set(keys)].reduce((total, key) => total + (facet[key] ?? 0), 0);
	if (countryFilters.length === 0 && journalFilters.length === 0) {
		return data.statistics.total_articles;
	}
	if (journalFilters.length === 0) return sumOf(data.facets.countries, countryFilters);
	if (countryFilters.length === 0) return sumOf(data.facets.newspapers, journalFilters);

	const countriesOf = new Map<string, Set<string>>();
	for (const categoryData of Object.values(data.analysis)) {
		for (const article of categoryData.articles) {
			let countries = countriesOf.get(article.newspaper);
			if (!countries) {
				countries = new Set();
				countriesOf.set(article.newspaper, countries);
			}
			countries.add(article.country);
		}
	}
	const selectedCountries = new Set(countryFilters);
	const inSelectedCountry = journalFilters.filter((newspaper) =>
		[...(countriesOf.get(newspaper) ?? [])].some((country) => selectedCountries.has(country))
	);
	return sumOf(data.facets.newspapers, inSelectedCountry);
}

/**
 * Filter a single category analysis
 */
function filterCategoryAnalysis(
	categoryData: ExtremeCategoryAnalysis,
	countryFilters: string[],
	journalFilters: string[]
): ExtremeCategoryAnalysis {
	// Filter articles based on country and journal filters
	const filteredArticles = categoryData.articles.filter((article: ExtremeArticle) => {
		// Apply country filter
		if (countryFilters.length > 0 && !countryFilters.includes(article.country)) {
			return false;
		}

		// Apply journal filter
		if (journalFilters.length > 0 && !journalFilters.includes(article.newspaper)) {
			return false;
		}

		return true;
	});

	// Recalculate keyword frequencies based on filtered articles
	const { subject: subjectKeywords, spatial: spatialKeywords } = countKeywords(filteredArticles);

	// Recalculate facet distributions
	const byCountry: Record<string, number> = {};
	const byNewspaper: Record<string, number> = {};

	filteredArticles.forEach((article: ExtremeArticle) => {
		byCountry[article.country] = (byCountry[article.country] || 0) + 1;
		byNewspaper[article.newspaper] = (byNewspaper[article.newspaper] || 0) + 1;
	});

	// Recalculate keywords by facet
	const keywordsByCountry: Record<
		string,
		{ subject: Record<string, number>; spatial: Record<string, number> }
	> = {};
	const keywordsByNewspaper: Record<
		string,
		{ subject: Record<string, number>; spatial: Record<string, number> }
	> = {};

	filteredArticles.forEach((article: ExtremeArticle) => {
		// Initialize country entry if needed
		if (!keywordsByCountry[article.country]) {
			keywordsByCountry[article.country] = { subject: {}, spatial: {} };
		}

		// Initialize newspaper entry if needed
		if (!keywordsByNewspaper[article.newspaper]) {
			keywordsByNewspaper[article.newspaper] = { subject: {}, spatial: {} };
		}

		// Count keywords by country
		article.subject_keywords.forEach((keyword: string) => {
			keywordsByCountry[article.country].subject[keyword] =
				(keywordsByCountry[article.country].subject[keyword] || 0) + 1;
		});
		article.spatial_keywords.forEach((keyword: string) => {
			keywordsByCountry[article.country].spatial[keyword] =
				(keywordsByCountry[article.country].spatial[keyword] || 0) + 1;
		});

		// Count keywords by newspaper
		article.subject_keywords.forEach((keyword: string) => {
			keywordsByNewspaper[article.newspaper].subject[keyword] =
				(keywordsByNewspaper[article.newspaper].subject[keyword] || 0) + 1;
		});
		article.spatial_keywords.forEach((keyword: string) => {
			keywordsByNewspaper[article.newspaper].spatial[keyword] =
				(keywordsByNewspaper[article.newspaper].spatial[keyword] || 0) + 1;
		});
	});

	return {
		subject: subjectKeywords,
		spatial: spatialKeywords,
		by_country: byCountry,
		by_newspaper: byNewspaper,
		keywords_by_country: keywordsByCountry,
		keywords_by_newspaper: keywordsByNewspaper,
		articles: filteredArticles
	};
}

/**
 * Calculate statistics for filtered data. `total_articles` is the filtered
 * corpus from `filteredCorpusSize`, never below the distinct articles actually
 * in the filtered categories, so a payload whose facets missed an article
 * cannot push a share over 100%.
 */
function calculateFilteredStatistics(
	analysis: Record<ExtremeCategory, ExtremeCategoryAnalysis>,
	corpusSize: number
): ExtremeStatistics {
	const distinct = new Set<string>();
	for (const categoryData of Object.values(analysis)) {
		for (const article of categoryData.articles) distinct.add(String(article.id));
	}
	return {
		total_articles: Math.max(corpusSize, distinct.size),
		subjectivity_high_count: analysis.subjectivity_extreme_high?.articles.length || 0,
		subjectivity_low_count: analysis.subjectivity_extreme_low?.articles.length || 0,
		polarity_very_negative_count: analysis.polarity_very_negative?.articles.length || 0,
		polarity_very_positive_count: analysis.polarity_very_positive?.articles.length || 0,
		centrality_very_central_count: analysis.centrality_very_central?.articles.length || 0,
		centrality_not_central_count: analysis.centrality_not_central?.articles.length || 0
	};
}
