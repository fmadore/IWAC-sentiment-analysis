/**
 * Pure store derivations — unit tests
 *
 * These cover the exact logic the runes migration relies on: the article
 * filter predicate, journal aggregation, and the comparison build/filter/
 * statistics pipeline. The legacy derived stores and the new reactive
 * accessors both delegate here, so green tests prove behavioural parity.
 */
import { describe, it, expect } from 'vitest';
import type {
	Article,
	CentralityValue,
	ComparisonData,
	DiscrepancyFilter,
	PolarityValue,
	SubjectivityScore
} from '#lib/types/data.js';
import { NOT_ANNOTATED } from '#lib/domain/sentimentContract.js';
import {
	filterArticles,
	computeAvailableJournals,
	calculateDiscrepancies,
	buildComparisonData,
	filterComparisons,
	comparablePopulation,
	computeComparisonStatistics,
	dimensionSubset,
	selectionDiff,
	calculatePanelSpread,
	summarizePanelFlags
} from './derivations';

function article(id: number, overrides: Partial<Article> = {}): Article {
	return {
		'o:id': id,
		'o:title': `Article ${id}`,
		journal_source: 'Le Journal',
		Newspaper: 'Le Journal',
		Country: 'Bénin',
		publication_date: '2020-01-01',
		sentiment_analysis: {
			centralite_islam_musulmans: 'Central',
			centralite_justification: null,
			subjectivite_score: 3,
			subjectivite_justification: null,
			polarite: 'Neutre',
			polarite_justification: null
		},
		dataset_id: 'chatgpt',
		...overrides
	};
}

const noFilters = {
	countries: [],
	journals: [],
	polarities: [],
	subjectivities: [],
	centralities: []
};

describe('filterArticles', () => {
	it('returns everything when no filters are active', () => {
		const articles = [article(1), article(2)];
		expect(filterArticles(articles, noFilters)).toHaveLength(2);
	});

	it('filters by country', () => {
		const articles = [article(1, { Country: 'Bénin' }), article(2, { Country: 'Togo' })];
		const result = filterArticles(articles, { ...noFilters, countries: ['Togo'] });
		expect(result.map((a) => a['o:id'])).toEqual([2]);
	});

	it('filters by journal using getJournalName resolution', () => {
		const articles = [
			article(1, { journal_source: 'Fraternité' }),
			article(2, { journal_source: undefined, Newspaper: 'La Nation' })
		];
		expect(
			filterArticles(articles, { ...noFilters, journals: ['La Nation'] }).map((a) => a['o:id'])
		).toEqual([2]);
	});

	// A missing rating is a fourth thing. "Non applicable" and "Non abordé" are
	// verdicts a model returned; null is a rating it never produced (Qwen's
	// declined rows, the articles no model annotates). The chips must keep them
	// apart, or the table disagrees with the charts, which skip nulls.
	describe('the "not annotated" bucket', () => {
		const ids = (articles: Article[]) => articles.map((a) => a['o:id']);
		const unrated = article(1, { sentiment_analysis: null });
		const noStance = article(2, {
			sentiment_analysis: {
				centralite_islam_musulmans: 'Non abordé',
				centralite_justification: null,
				subjectivite_score: null,
				subjectivite_justification: null,
				polarite: 'Non applicable',
				polarite_justification: null
			}
		});
		const rated = article(3);
		const all = [unrated, noStance, rated];

		it('keeps a missing polarity apart from "Non applicable"', () => {
			expect(ids(filterArticles(all, { ...noFilters, polarities: [NOT_ANNOTATED] }))).toEqual([1]);
			expect(ids(filterArticles(all, { ...noFilters, polarities: ['Non applicable'] }))).toEqual([
				2
			]);
			expect(filterArticles(all, { ...noFilters, polarities: ['Positif'] })).toHaveLength(0);
		});

		it('keeps a missing centrality apart from "Non abordé"', () => {
			expect(ids(filterArticles(all, { ...noFilters, centralities: [NOT_ANNOTATED] }))).toEqual([
				1
			]);
			expect(ids(filterArticles(all, { ...noFilters, centralities: ['Non abordé'] }))).toEqual([2]);
		});

		it('selects a null subjectivity only through the bucket', () => {
			expect(ids(filterArticles(all, { ...noFilters, subjectivities: ['3'] }))).toEqual([3]);
			expect(ids(filterArticles(all, { ...noFilters, subjectivities: [NOT_ANNOTATED] }))).toEqual([
				1, 2
			]);
			expect(
				ids(filterArticles(all, { ...noFilters, subjectivities: ['3', NOT_ANNOTATED] }))
			).toEqual([1, 2, 3]);
		});
	});
});

describe('computeAvailableJournals', () => {
	it('returns sorted, de-duplicated journal names', () => {
		const articles = [
			article(1, { journal_source: 'Zebra' }),
			article(2, { journal_source: 'Alpha' }),
			article(3, { journal_source: 'Alpha' })
		];
		expect(computeAvailableJournals(articles, [])).toEqual(['Alpha', 'Zebra']);
	});

	it('scopes to selected countries when provided', () => {
		const articles = [
			article(1, { journal_source: 'Bénin Paper', Country: 'Bénin' }),
			article(2, { journal_source: 'Togo Paper', Country: 'Togo' })
		];
		expect(computeAvailableJournals(articles, ['Togo'])).toEqual(['Togo Paper']);
	});
});

const sa = (
	polarite: PolarityValue,
	subjectivite_score: SubjectivityScore | null,
	centralite: CentralityValue
): Article['sentiment_analysis'] => ({
	centralite_islam_musulmans: centralite,
	centralite_justification: null,
	subjectivite_score,
	subjectivite_justification: null,
	polarite,
	polarite_justification: null
});

// calculateDiscrepancies has its canonical, exhaustive suite in comparison.test.ts
// (null handling, per-dimension diffs, conflict thresholds, edge cases).

function comparisonArticle(id: number, country = 'Bénin'): Article {
	return article(id, { Country: country });
}

describe('buildComparisonData', () => {
	const datasets: Record<string, Article[]> = {
		chatgpt: [comparisonArticle(1), comparisonArticle(2)],
		gemini: [comparisonArticle(1), comparisonArticle(3)]
	};

	it('returns an empty list outside comparison mode', () => {
		expect(buildComparisonData(datasets, false, 'chatgpt-gemini')).toEqual([]);
	});

	it('returns an empty list when a side of the pair is unloaded', () => {
		expect(buildComparisonData({ chatgpt: datasets.chatgpt }, true, 'chatgpt-gemini')).toEqual([]);
	});

	it('pairs articles present in both datasets by o:id', () => {
		const result = buildComparisonData(datasets, true, 'chatgpt-gemini');
		expect(result.map((c) => c.article['o:id'])).toEqual([1]);
		expect(result[0].modelAId).toBe('chatgpt');
		expect(result[0].modelBId).toBe('gemini');
	});
});

const baseFilter: DiscrepancyFilter = {
	minDifference: 0,
	maxDifference: 15,
	dimensions: ['polarity', 'subjectivity', 'centrality'],
	excludeNonApplicable: false
};

function comparison(id: number, polA: PolarityValue, polB: PolarityValue): ComparisonData {
	const modelA = sa(polA, 3, 'Central');
	const modelB = sa(polB, 3, 'Central');
	return {
		article: comparisonArticle(id),
		modelA,
		modelB,
		modelAId: 'chatgpt',
		modelBId: 'gemini',
		discrepancies: calculateDiscrepancies(modelA, modelB)
	};
}

describe('filterComparisons', () => {
	it('keeps only rows within the difference range', () => {
		const rows = [
			comparison(1, 'Très positif', 'Très négatif'), // polarityDiff 4
			comparison(2, 'Positif', 'Neutre') // polarityDiff 1
		];
		const result = filterComparisons(rows, { ...baseFilter, minDifference: 3 }, [], []);
		expect(result.map((c) => c.article['o:id'])).toEqual([1]);
	});

	it('drops rows that differ only on unselected dimensions', () => {
		const rows = [comparison(1, 'Très positif', 'Très négatif')];
		const result = filterComparisons(rows, { ...baseFilter, dimensions: ['subjectivity'] }, [], []);
		expect(result).toHaveLength(0); // polarity is not selected, nothing selected differs
	});

	it('never rewrites the measured gaps under a dimension subset (#244)', () => {
		const modelA = sa('Positif', 4, 'Très central');
		const modelB = sa('Neutre', 1, 'Marginal');
		const row: ComparisonData = {
			article: comparisonArticle(2233),
			modelA,
			modelB,
			modelAId: 'luna',
			modelBId: 'mistral-small',
			discrepancies: calculateDiscrepancies(modelA, modelB)
		};
		const measured = { ...row.discrepancies };
		const [kept] = filterComparisons([row], { ...baseFilter, dimensions: ['polarity'] }, [], []);
		// The very row, untouched: subjectivity 4 vs 1 is still a 3-step gap.
		expect(kept).toBe(row);
		expect(kept.discrepancies).toEqual(measured);
		expect(kept.discrepancies.subjectivityDiff).toBe(3);
		expect(kept.discrepancies.totalDiff).toBeGreaterThan(1);
		expect(selectionDiff(kept.discrepancies, ['polarity'])).toBe(1);
	});

	it('applies the difference range to the selection total', () => {
		// Polarity 1 apart, subjectivity 3 apart: a total of 4, a selection of 1.
		const modelA = sa('Positif', 4, 'Central');
		const modelB = sa('Neutre', 1, 'Central');
		const row: ComparisonData = {
			...comparison(1, 'Positif', 'Neutre'),
			modelA,
			modelB,
			discrepancies: calculateDiscrepancies(modelA, modelB)
		};
		const polarityOnly = {
			...baseFilter,
			dimensions: ['polarity'] as DiscrepancyFilter['dimensions']
		};
		expect(filterComparisons([row], { ...polarityOnly, minDifference: 2 }, [], [])).toEqual([]);
		expect(filterComparisons([row], { ...polarityOnly, maxDifference: 1 }, [], [])).toEqual([row]);
		// Every dimension selected: the range reads the measured total.
		expect(filterComparisons([row], { ...baseFilter, minDifference: 4 }, [], [])).toEqual([row]);
	});

	it('drops agreeing rows in the default all-dimensions state', () => {
		const rows = [comparison(1, 'Positif', 'Positif'), comparison(2, 'Positif', 'Neutre')];
		const result = filterComparisons(rows, baseFilter, [], []);
		expect(result.map((c) => c.article['o:id'])).toEqual([2]);
		// Nothing is masked, so the stored discrepancy is passed through as-is.
		expect(result[0]).toBe(rows[1]);
	});

	it('keeps agreeing rows when no dimension is selected', () => {
		const rows = [comparison(1, 'Positif', 'Positif'), comparison(2, 'Positif', 'Neutre')];
		const result = filterComparisons(rows, { ...baseFilter, dimensions: [] }, [], []);
		expect(result.map((c) => c.article['o:id'])).toEqual([1, 2]);
	});

	it('keeps the measured conflict flag under a dimension subset', () => {
		// Centrality is 3 apart, polarity 1: the flag is centrality's, and stays.
		const modelA = sa('Positif', 3, 'Très central');
		const modelB = sa('Neutre', 3, 'Marginal');
		const row: ComparisonData = {
			...comparison(1, 'Positif', 'Neutre'),
			modelA,
			modelB,
			discrepancies: calculateDiscrepancies(modelA, modelB)
		};
		const [kept] = filterComparisons([row], { ...baseFilter, dimensions: ['polarity'] }, [], []);
		expect(kept.discrepancies.hasConflict).toBe(true);
	});

	it('respects country filters', () => {
		const rows = [
			{ ...comparison(1, 'Très positif', 'Très négatif'), article: comparisonArticle(1, 'Togo') },
			comparison(2, 'Très positif', 'Très négatif')
		];
		const result = filterComparisons(rows, baseFilter, ['Togo'], []);
		expect(result.map((c) => c.article['o:id'])).toEqual([1]);
	});
});

describe('dimensionSubset', () => {
	it('is null when the selection total is the measured total', () => {
		expect(dimensionSubset([])).toBeNull();
		expect(dimensionSubset(['centrality', 'polarity', 'subjectivity'])).toBeNull();
	});

	it('lists one or two dimensions in their usual order', () => {
		expect(dimensionSubset(['centrality', 'polarity'])).toEqual(['polarity', 'centrality']);
		expect(dimensionSubset(['subjectivity'])).toEqual(['subjectivity']);
	});
});

describe('selectionDiff', () => {
	const disc = {
		polarityDiff: 1,
		subjectivityDiff: 3,
		centralityDiff: 2,
		totalDiff: 6,
		hasConflict: true,
		isComparable: true
	};

	it('sums the selected dimensions only', () => {
		expect(selectionDiff(disc, ['polarity'])).toBe(1);
		expect(selectionDiff(disc, ['subjectivity', 'centrality'])).toBe(5);
	});

	it('is the measured total without a subset', () => {
		expect(selectionDiff(disc, null)).toBe(6);
		expect(selectionDiff(disc, [])).toBe(6);
	});
});

describe('computeComparisonStatistics', () => {
	it('reports zeros for an empty population', () => {
		const stats = computeComparisonStatistics([]);
		expect(stats.totalArticles).toBe(0);
		expect(stats.totalDiscrepancies).toBe(0);
		expect(stats.averageDiscrepancy).toBe(0);
	});

	it('averages over every rated article, agreeing ones included', () => {
		const rows = [
			comparison(1, 'Très positif', 'Très négatif'),
			comparison(2, 'Positif', 'Positif'),
			comparison(3, 'Positif', 'Non applicable')
		];
		const stats = computeComparisonStatistics(comparablePopulation(rows, [], []));
		// Article 3 has no gap to measure: it is out of the numerator and the denominator.
		expect(stats.totalArticles).toBe(2);
		expect(stats.averageDiscrepancy).toBeCloseTo(4 / 2);
	});

	it('aggregates conflicts and averages over the population', () => {
		const rows = [
			comparison(1, 'Très positif', 'Très négatif'),
			comparison(2, 'Positif', 'Neutre')
		];
		const stats = computeComparisonStatistics(rows);
		expect(stats.totalArticles).toBe(2);
		expect(stats.totalDiscrepancies).toBe(2);
		expect(stats.polarityConflicts).toBe(2);
		expect(stats.highConflictArticles).toBe(1); // only the diff-of-4 row
		expect(stats.averageDiscrepancy).toBeCloseTo((4 + 1) / 2);
	});
});

describe('sharp-disagreement breakdown', () => {
	it('says which dimension tripped each flag, without changing the flag', () => {
		const subjectivityOnly = article(3);
		const other = article(3, {
			sentiment_analysis: { ...article(3).sentiment_analysis!, subjectivite_score: 1 }
		});
		subjectivityOnly.sentiment_analysis!.subjectivite_score = 5;
		const rows: ComparisonData[] = [
			comparison(1, 'Très positif', 'Très négatif'),
			{
				article: subjectivityOnly,
				modelA: subjectivityOnly.sentiment_analysis,
				modelB: other.sentiment_analysis,
				modelAId: 'chatgpt',
				modelBId: 'gemini',
				discrepancies: calculateDiscrepancies(
					subjectivityOnly.sentiment_analysis,
					other.sentiment_analysis
				)
			}
		];
		const stats = computeComparisonStatistics(rows);
		expect(stats.highConflictArticles).toBe(2);
		expect(stats.highConflictBy).toEqual({
			polarity: 1,
			subjectivity: 1,
			centrality: 0,
			subjectivityOnly: 1
		});
	});

	it('counts the country facet with sets, as before', () => {
		const rows = [
			{ ...comparison(1, 'Positif', 'Positif'), article: article(1, { Country: 'Togo' }) },
			comparison(2, 'Positif', 'Positif')
		];
		expect(comparablePopulation(rows, ['Togo'], [])).toHaveLength(1);
	});
});

describe('panel spread', () => {
	const analysis = (
		polarite: PolarityValue,
		subjectivite_score: SubjectivityScore,
		centrality: CentralityValue = 'Central'
	) => ({
		...article(1).sentiment_analysis!,
		polarite,
		subjectivite_score,
		centralite_islam_musulmans: centrality
	});

	it('measures the spread over a panel of any size', () => {
		const six = Array.from({ length: 6 }, (_, i) => analysis('Neutre', i % 2 ? 1 : 4));
		expect(calculatePanelSpread(six).subjectivitySpread).toBe(3);
	});

	it('breaks the flag down by dimension, counting subjectivity-only flags', () => {
		const breakdown = summarizePanelFlags([
			[analysis('Neutre', 1), analysis('Neutre', 4)],
			[analysis('Très positif', 1), analysis('Négatif', 5)],
			[analysis('Neutre', 2), analysis('Positif', 3)],
			[analysis('Non applicable', 1), analysis('Neutre', 5)]
		]);
		expect(breakdown).toEqual({
			flagged: 2,
			comparable: 3,
			polarity: 1,
			centrality: 0,
			subjectivity: 2,
			subjectivityOnly: 1
		});
	});
});
