import { describe, it, expect } from 'vitest';
import type { Article, PolarityValue } from '#lib/types/data.js';
import {
	aggregateByJournalAndDimension,
	aggregateByYearAndDimension,
	aggregateByCountryAndYear,
	countryOrder,
	computeDimensionShares,
	aggregateDisagreement,
	bucketDecade,
	aggregateByHijriMonth,
	extractYear,
	getSubjectivityLabel,
	partialFinalYear
} from './chartAggregators';

function article(
	id: number,
	journal: string,
	polarite: PolarityValue | null,
	overrides: Partial<Article> = {}
): Article {
	return {
		'o:id': id,
		journal_source: journal,
		Newspaper: journal,
		Country: 'Bénin',
		sentiment_analysis: polarite
			? {
					centralite_islam_musulmans: 'Central',
					centralite_justification: null,
					subjectivite_score: 3,
					subjectivite_justification: null,
					polarite,
					polarite_justification: null
				}
			: null,
		dataset_id: 'chatgpt',
		...overrides
	};
}

const labels = ['Positif', 'Neutre', 'Négatif'];

describe('aggregateByJournalAndDimension', () => {
	it('groups counts by journal with every label pre-seeded', () => {
		const result = aggregateByJournalAndDimension(
			[article(1, 'A', 'Positif'), article(2, 'A', 'Neutre'), article(3, 'B', 'Positif')],
			labels,
			(a) => a.sentiment_analysis?.polarite ?? null
		);
		expect(result.newspaperList).toEqual(['A', 'B']);
		expect(result.articlesAnalyzed).toBe(3);
		expect(result.newspaperCounts.A).toEqual({ Positif: 1, Neutre: 1, Négatif: 0 });
		expect(result.newspaperCounts.B).toEqual({ Positif: 1, Neutre: 0, Négatif: 0 });
	});

	it('skips articles whose key resolver returns null', () => {
		const result = aggregateByJournalAndDimension(
			[article(1, 'A', null), article(2, 'A', 'Positif')],
			labels,
			(a) => a.sentiment_analysis?.polarite ?? null
		);
		expect(result.articlesAnalyzed).toBe(1);
		expect(result.newspaperList).toEqual(['A']);
	});

	it('ignores keys not present in the label set', () => {
		const result = aggregateByJournalAndDimension(
			[article(1, 'A', 'Inconnu' as never)],
			labels,
			(a) => a.sentiment_analysis?.polarite ?? null
		);
		// counted as analysed (journal seen) but no label bucket incremented
		expect(result.articlesAnalyzed).toBe(1);
		expect(result.newspaperCounts.A).toEqual({ Positif: 0, Neutre: 0, Négatif: 0 });
	});

	it('sorts the journal list', () => {
		const result = aggregateByJournalAndDimension(
			[article(1, 'Zebra', 'Positif'), article(2, 'Alpha', 'Positif')],
			labels,
			(a) => a.sentiment_analysis?.polarite ?? null
		);
		expect(result.newspaperList).toEqual(['Alpha', 'Zebra']);
	});
});

describe('extractYear', () => {
	it('returns the 4-digit year of the publication date', () => {
		expect(extractYear(article(1, 'A', 'Positif', { publication_date: '1998-05-12' }))).toBe(
			'1998'
		);
	});

	it('returns null when the publication date is missing or empty', () => {
		expect(extractYear(article(1, 'A', 'Positif'))).toBeNull();
		expect(extractYear(article(2, 'A', 'Positif', { publication_date: '' }))).toBeNull();
	});
});

describe('aggregateByYearAndDimension', () => {
	const getPolarity = (a: Article) => a.sentiment_analysis?.polarite ?? null;

	it('groups counts by year with every label pre-seeded', () => {
		const result = aggregateByYearAndDimension(
			[
				article(1, 'A', 'Positif', { publication_date: '2001-01-01' }),
				article(2, 'A', 'Neutre', { publication_date: '2001-06-30' }),
				article(3, 'B', 'Positif', { publication_date: '2003-12-31' })
			],
			labels,
			getPolarity
		);
		// 2002 holds no article and still takes its place on the axis.
		expect(result.years).toEqual(['2001', '2002', '2003']);
		expect(result.yearlyCounts['2002']).toEqual({ Positif: 0, Neutre: 0, Négatif: 0 });
		expect(result.articlesAnalyzed).toBe(3);
		expect(result.yearlyCounts['2001']).toEqual({ Positif: 1, Neutre: 1, Négatif: 0 });
		expect(result.yearlyCounts['2003']).toEqual({ Positif: 1, Neutre: 0, Négatif: 0 });
	});

	it('skips articles without a publication date or with a null key', () => {
		const result = aggregateByYearAndDimension(
			[
				article(1, 'A', 'Positif'), // no publication_date
				article(2, 'A', null, { publication_date: '2001-01-01' }), // null key
				article(3, 'A', 'Positif', { publication_date: '2001-01-01' })
			],
			labels,
			getPolarity
		);
		expect(result.articlesAnalyzed).toBe(1);
		expect(result.years).toEqual(['2001']);
	});

	it('skips keys not present in the label set entirely (not counted)', () => {
		const result = aggregateByYearAndDimension(
			[article(1, 'A', 'Inconnu' as never, { publication_date: '2001-01-01' })],
			labels,
			getPolarity
		);
		expect(result.articlesAnalyzed).toBe(0);
		expect(result.years).toEqual([]);
	});

	it('sorts the year list', () => {
		const result = aggregateByYearAndDimension(
			[
				article(1, 'A', 'Positif', { publication_date: '2010-01-01' }),
				article(2, 'A', 'Positif', { publication_date: '1995-01-01' })
			],
			labels,
			getPolarity
		);
		expect(result.years[0]).toBe('1995');
		expect(result.years.at(-1)).toBe('2010');
		expect(result.years).toEqual(result.years.toSorted());
	});
});

describe('aggregateByCountryAndYear', () => {
	it('counts articles per country per year', () => {
		const result = aggregateByCountryAndYear([
			article(1, 'A', 'Positif', { publication_date: '2001-01-01', Country: 'Bénin' }),
			article(2, 'A', 'Positif', { publication_date: '2001-02-02', Country: 'Bénin' }),
			article(3, 'B', 'Positif', { publication_date: '2003-03-03', Country: 'Togo' })
		]);
		expect(result.countries).toEqual(['Bénin', 'Togo']);
		expect(result.years).toEqual(['2001', '2002', '2003']);
		expect(result.articlesAnalyzed).toBe(3);
		expect(result.countryYearCounts['Bénin']).toEqual({ '2001': 2 });
		expect(result.countryYearCounts['Togo']).toEqual({ '2003': 1 });
	});

	it('skips articles missing the date or the country', () => {
		const result = aggregateByCountryAndYear([
			article(1, 'A', 'Positif', { Country: 'Bénin' }), // no date
			article(2, 'A', 'Positif', { publication_date: '2001-01-01', Country: undefined }),
			article(3, 'A', 'Positif', { publication_date: '2001-01-01', Country: 'Bénin' })
		]);
		expect(result.articlesAnalyzed).toBe(1);
		expect(result.countries).toEqual(['Bénin']);
	});

	it('keeps countries in first-seen order and sorts the year union', () => {
		const result = aggregateByCountryAndYear([
			article(1, 'A', 'Positif', { publication_date: '2010-01-01', Country: 'Togo' }),
			article(2, 'A', 'Positif', { publication_date: '1995-01-01', Country: 'Bénin' })
		]);
		expect(result.countries).toEqual(['Togo', 'Bénin']);
		expect(result.years[0]).toBe('1995');
		expect(result.years).toHaveLength(16);
	});

	it('follows the corpus order, whatever the selection meets first', () => {
		const corpus = [
			article(1, 'A', 'Positif', { publication_date: '2001-01-01', Country: 'Burkina Faso' }),
			article(2, 'A', 'Positif', { publication_date: '2001-01-01', Country: 'Bénin' }),
			article(3, 'A', 'Positif', { publication_date: '2001-01-01', Country: 'Togo' })
		];
		const order = countryOrder(corpus);
		expect(order).toEqual(['Burkina Faso', 'Bénin', 'Togo']);
		const selection = aggregateByCountryAndYear([corpus[2], corpus[1]], order);
		expect(selection.countries).toEqual(['Bénin', 'Togo']);
	});
});

describe('getSubjectivityLabel', () => {
	it('maps 1-5 to French labels', () => {
		expect(getSubjectivityLabel(1)).toBe('Factuel');
		expect(getSubjectivityLabel(2)).toBe('Plutôt factuel');
		expect(getSubjectivityLabel(3)).toBe('Mixte');
		expect(getSubjectivityLabel(4)).toBe('Plutôt subjectif');
		expect(getSubjectivityLabel(5)).toBe('Subjectif');
	});

	it('falls back to "Non applicable" for null/unknown', () => {
		expect(getSubjectivityLabel(null)).toBe('Non applicable');
		expect(getSubjectivityLabel(undefined)).toBe('Non applicable');
		expect(getSubjectivityLabel(0)).toBe('Non applicable');
	});
});

describe('computeDimensionShares', () => {
	const labels = ['Positif', 'Neutre', 'Négatif'];

	it('converts counts to percentages that sum to 100 per year', () => {
		const shares = computeDimensionShares(
			{ '2010': { Positif: 3, Neutre: 1, Négatif: 0 } },
			['2010'],
			labels
		);

		expect(shares['2010'].Positif.value).toBeCloseTo(75);
		expect(shares['2010'].Neutre.value).toBeCloseTo(25);
		expect(shares['2010'].Négatif.value).toBe(0);

		const total = labels.reduce((sum, label) => sum + (shares['2010'][label].value ?? 0), 0);
		expect(total).toBeCloseTo(100);
	});

	it('carries the raw count alongside each percentage', () => {
		const shares = computeDimensionShares(
			{ '2010': { Positif: 3, Neutre: 1, Négatif: 0 } },
			['2010'],
			labels
		);

		expect(shares['2010'].Positif.rawCount).toBe(3);
		expect(shares['2010'].Négatif.rawCount).toBe(0);
	});

	it('normalizes against the plotted labels only, not other buckets present', () => {
		// 'Non applicable' is excluded from `labels`, so it must not dilute the
		// bands — otherwise they would visibly fail to reach 100%.
		const shares = computeDimensionShares(
			{ '2010': { Positif: 1, Neutre: 1, Négatif: 0, 'Non applicable': 98 } },
			['2010'],
			labels
		);

		expect(shares['2010'].Positif.value).toBeCloseTo(50);
		expect(shares['2010'].Neutre.value).toBeCloseTo(50);
	});

	it('yields no share, not 0% or NaN, for a year with no plotted articles', () => {
		const shares = computeDimensionShares(
			{ '2010': { Positif: 0, Neutre: 0, Négatif: 0 } },
			['2010'],
			labels
		);

		labels.forEach((label) => {
			expect(shares['2010'][label]).toEqual({ value: null, rawCount: 0 });
		});
	});

	it('tolerates a year missing from the counts map', () => {
		const shares = computeDimensionShares({}, ['1999'], labels);
		expect(shares['1999'].Positif).toEqual({ value: null, rawCount: 0 });
	});
});

describe('bucketDecade', () => {
	it('floors a year to its decade', () => {
		expect(bucketDecade('1994-06-01')).toBe('1990s');
		expect(bucketDecade('2000-01-01')).toBe('2000s');
		expect(bucketDecade('2019-12-31')).toBe('2010s');
	});

	it('returns null for the partial dates the corpus contains', () => {
		expect(bucketDecade(undefined)).toBeNull();
		expect(bucketDecade('N/A')).toBeNull();
		expect(bucketDecade('')).toBeNull();
	});
});

describe('aggregateDisagreement', () => {
	const row = (key: string | null, totalDiff: number, hasConflict = false) => ({
		key,
		totalDiff,
		hasConflict
	});

	it('averages the discrepancy per bucket', () => {
		const rows = [
			...Array.from({ length: 10 }, () => row('1990s', 2)),
			...Array.from({ length: 10 }, () => row('1990s', 4))
		];
		const [bucket] = aggregateDisagreement(rows);

		expect(bucket.key).toBe('1990s');
		expect(bucket.meanTotal).toBeCloseTo(3);
		expect(bucket.n).toBe(20);
	});

	it('reports the conflict rate as a percentage', () => {
		const rows = [
			...Array.from({ length: 5 }, () => row('A', 4, true)),
			...Array.from({ length: 15 }, () => row('A', 1, false))
		];
		expect(aggregateDisagreement(rows)[0].conflictRate).toBeCloseTo(25);
	});

	it('drops buckets below the minimum so a handful of cases cannot read as a finding', () => {
		const rows = [
			...Array.from({ length: 25 }, () => row('Big', 1)),
			...Array.from({ length: 3 }, () => row('Tiny', 9))
		];
		expect(aggregateDisagreement(rows).map((b) => b.key)).toEqual(['Big']);
	});

	it('honours a custom minimum', () => {
		const rows = Array.from({ length: 5 }, () => row('A', 1));
		expect(aggregateDisagreement(rows, 5)).toHaveLength(1);
		expect(aggregateDisagreement(rows, 6)).toHaveLength(0);
	});

	it('skips rows with no bucket key', () => {
		const rows = [
			...Array.from({ length: 20 }, () => row('A', 2)),
			...Array.from({ length: 20 }, () => row(null, 99))
		];
		const buckets = aggregateDisagreement(rows);
		expect(buckets).toHaveLength(1);
		expect(buckets[0].meanTotal).toBeCloseTo(2);
	});
});

describe('aggregateByHijriMonth', () => {
	const CENTRALITY = { 'Non abordé': 1, Marginal: 2, Central: 4 };

	function dated(date: string, centrality?: string): Article {
		return {
			'o:id': Math.random(),
			journal_source: 'J',
			Newspaper: 'J',
			publication_date: date,
			dataset_id: 'chatgpt',
			sentiment_analysis: centrality
				? {
						centralite_islam_musulmans: centrality,
						centralite_justification: null,
						subjectivite_score: null,
						subjectivite_justification: null,
						polarite: null,
						polarite_justification: null
					}
				: null
		} as Article;
	}

	it('returns twelve buckets in calendar order', () => {
		const result = aggregateByHijriMonth([dated('2024-03-11')], CENTRALITY);
		expect(result.buckets).toHaveLength(12);
		expect(result.buckets.map((b) => b.month)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
	});

	it('places a date in its Hijri month', () => {
		// 11 March 2024 = 1 Ramadan 1445 (month 9).
		const result = aggregateByHijriMonth([dated('2024-03-11')], CENTRALITY);
		expect(result.buckets[8].count).toBe(1);
		expect(result.total).toBe(1);
	});

	it('computes the coverage index against an even twelfth', () => {
		// 12 articles all in one month: index 12 there, 0 elsewhere.
		const articles = Array.from({ length: 12 }, () => dated('2024-03-11'));
		const result = aggregateByHijriMonth(articles, CENTRALITY);

		expect(result.buckets[8].index).toBeCloseTo(12);
		expect(result.buckets[0].index).toBe(0);
	});

	it('averages centrality only over analysed articles', () => {
		const result = aggregateByHijriMonth(
			[dated('2024-03-11', 'Central'), dated('2024-03-12', 'Marginal'), dated('2024-03-13')],
			CENTRALITY
		);

		expect(result.buckets[8].count).toBe(3);
		expect(result.buckets[8].centrality.n).toBe(2);
		expect(result.buckets[8].centrality.mean).toBeCloseTo(3);
	});

	it('reports null centrality rather than 0 for a month with nothing analysed', () => {
		const result = aggregateByHijriMonth([dated('2024-03-11')], CENTRALITY);
		expect(result.buckets[8].centrality.mean).toBeNull();
	});

	it('uses stored Umm al-Qura months before the arithmetic fallback', () => {
		const canonical = {
			...dated('2024-03-10', 'Central'),
			hijri_month: 9,
			hijri_year: 1445,
			hijri_day: 1
		};
		const result = aggregateByHijriMonth([canonical, dated('2024-03-10', 'Marginal')], CENTRALITY);
		expect(result.buckets[8].count).toBe(1);
		expect(result.buckets[8].centrality.mean).toBe(4);
		expect(result.buckets[7].count).toBe(1);
	});

	it('counts non-applicable ratings as coverage without averaging them as zero', () => {
		const result = aggregateByHijriMonth(
			[dated('2024-03-11', 'Non applicable'), dated('2024-03-12', 'Non abordé')],
			{ ...CENTRALITY, 'Non applicable': 0 }
		);
		expect(result.buckets[8]).toMatchObject({ count: 2, centrality: { n: 1, mean: 1 } });
	});

	it('rejects impossible publication dates instead of moving them to another month', () => {
		const result = aggregateByHijriMonth([dated('2024-04-31'), dated('2023-02-29')], CENTRALITY);
		expect(result.total).toBe(0);
		expect(result.undated).toBe(2);
	});

	it('counts undated articles separately instead of bucketing them', () => {
		const result = aggregateByHijriMonth(
			[dated('2024-03-11'), dated('N/A'), dated('2024')],
			CENTRALITY
		);
		expect(result.total).toBe(1);
		expect(result.undated).toBe(2);
	});
});

describe('partialFinalYear', () => {
	const dated = (...dates: (string | null)[]) =>
		dates.map((publication_date) => ({ publication_date }));

	it('names the last year and the month the collection stops', () => {
		expect(partialFinalYear(dated('2024-12-30', '2025-05-13', '2025-02', null))).toEqual({
			year: '2025',
			month: '2025-05'
		});
	});

	it('is null for a full year, and when the last year has no month to read', () => {
		expect(partialFinalYear(dated('2024-12-30'))).toBeNull();
		expect(partialFinalYear(dated('2024-06-01', '2025'))).toBeNull();
		expect(partialFinalYear([])).toBeNull();
	});

	it('ignores non-numeric date placeholders such as N/A', () => {
		expect(partialFinalYear(dated('2024-12-30', '2025-05-13', 'N/A', 'Unknown'))).toEqual({
			year: '2025',
			month: '2025-05'
		});
	});
});
