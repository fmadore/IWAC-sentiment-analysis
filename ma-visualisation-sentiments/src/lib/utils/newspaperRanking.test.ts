import { describe, it, expect } from 'vitest';
import type { Article, PolarityValue } from '#lib/types/data.js';
import {
	getMeasureValue,
	rankAcrossModels,
	rankNewspapers,
	countExcludedNewspapers,
	isProportionMeasure,
	MEASURE_SCALES
} from './newspaperRanking';

function article(
	newspaper: string,
	analysis: Partial<NonNullable<Article['sentiment_analysis']>> | null
): Article {
	return {
		'o:id': Math.random(),
		Newspaper: newspaper,
		journal_source: newspaper,
		dataset_id: 'chatgpt',
		sentiment_analysis: analysis
			? {
					centralite_islam_musulmans: null,
					centralite_justification: null,
					subjectivite_score: null,
					subjectivite_justification: null,
					polarite: null,
					polarite_justification: null,
					...analysis
				}
			: null
	} as Article;
}

/** n copies of one newspaper's articles at a fixed polarity. */
function repeat(newspaper: string, polarite: PolarityValue, count: number): Article[] {
	return Array.from({ length: count }, () => article(newspaper, { polarite }));
}

describe('getMeasureValue', () => {
	it('centres polarity on zero', () => {
		expect(getMeasureValue(article('J', { polarite: 'Neutre' }), 'polarity')).toBe(0);
		expect(getMeasureValue(article('J', { polarite: 'Très positif' }), 'polarity')).toBe(2);
		expect(getMeasureValue(article('J', { polarite: 'Très négatif' }), 'polarity')).toBe(-2);
	});

	it('excludes "Non applicable" from polarity rather than scoring it neutral', () => {
		// Scoring a refusal as 0 would pull a title toward the middle in
		// proportion to how often its articles were unratable.
		expect(getMeasureValue(article('J', { polarite: 'Non applicable' }), 'polarity')).toBeNull();
	});

	it('keeps subjectivity and centrality on their 1-5 scales', () => {
		expect(getMeasureValue(article('J', { subjectivite_score: 4 }), 'subjectivity')).toBe(4);
		expect(
			getMeasureValue(article('J', { centralite_islam_musulmans: 'Très central' }), 'centrality')
		).toBe(5);
		expect(
			getMeasureValue(article('J', { centralite_islam_musulmans: 'Non abordé' }), 'centrality')
		).toBe(1);
	});

	it('returns null for unanalysed articles and out-of-range scores', () => {
		expect(getMeasureValue(article('J', null), 'polarity')).toBeNull();
		expect(
			getMeasureValue(article('J', { subjectivite_score: 0 as never }), 'subjectivity')
		).toBeNull();
		expect(
			getMeasureValue(article('J', { subjectivite_score: 9 as never }), 'subjectivity')
		).toBeNull();
		expect(getMeasureValue(article('J', { polarite: 'inventé' as never }), 'polarity')).toBeNull();
	});
});

describe('rankNewspapers', () => {
	it('computes the mean per newspaper and sorts ascending', () => {
		const articles = [
			...repeat('Positive Daily', 'Positif', 30),
			...repeat('Negative Daily', 'Négatif', 30)
		];
		const ranks = rankNewspapers(articles, 'polarity');

		expect(ranks.map((r) => r.newspaper)).toEqual(['Negative Daily', 'Positive Daily']);
		expect(ranks[0].mean).toBeCloseTo(-1);
		expect(ranks[1].mean).toBeCloseTo(1);
	});

	it('gives a zero-width interval when every article agrees', () => {
		const ranks = rankNewspapers(repeat('J', 'Positif', 40), 'polarity');
		expect(ranks[0].standardDeviation).toBe(0);
		expect(ranks[0].confidence).toBe(0);
	});

	it('widens the interval as the spread grows', () => {
		const tight = rankNewspapers(
			[...repeat('J', 'Positif', 20), ...repeat('J', 'Neutre', 20)],
			'polarity'
		)[0];
		const wide = rankNewspapers(
			[...repeat('K', 'Très positif', 20), ...repeat('K', 'Très négatif', 20)],
			'polarity'
		)[0];

		expect(wide.confidence).toBeGreaterThan(tight.confidence);
	});

	it('narrows the interval as n grows at a fixed spread', () => {
		const small = rankNewspapers(
			[...repeat('J', 'Positif', 15), ...repeat('J', 'Négatif', 15)],
			'polarity'
		)[0];
		const large = rankNewspapers(
			[...repeat('K', 'Positif', 150), ...repeat('K', 'Négatif', 150)],
			'polarity'
		)[0];

		expect(large.confidence).toBeLessThan(small.confidence);
		expect(large.mean).toBeCloseTo(small.mean);
	});

	it('excludes newspapers below the article threshold', () => {
		// A mean of +2.00 from three articles invites a reading it cannot support.
		const articles = [...repeat('Big', 'Positif', 40), ...repeat('Tiny', 'Très positif', 3)];
		const ranks = rankNewspapers(articles, 'polarity');

		expect(ranks.map((r) => r.newspaper)).toEqual(['Big']);
	});

	it('honours a custom threshold', () => {
		const articles = [...repeat('Big', 'Positif', 40), ...repeat('Small', 'Neutre', 10)];
		expect(rankNewspapers(articles, 'polarity', 5)).toHaveLength(2);
		expect(rankNewspapers(articles, 'polarity', 20)).toHaveLength(1);
	});

	it('counts only rated articles towards n, not the newspaper total', () => {
		const articles = [
			...repeat('J', 'Positif', 30),
			...Array.from({ length: 50 }, () => article('J', { polarite: 'Non applicable' }))
		];
		expect(rankNewspapers(articles, 'polarity')[0].n).toBe(30);
	});

	it('returns nothing when no article can be rated', () => {
		expect(rankNewspapers([article('J', null)], 'polarity')).toEqual([]);
		expect(rankNewspapers([], 'polarity')).toEqual([]);
	});
});

describe('countExcludedNewspapers', () => {
	it('counts titles held back by the threshold', () => {
		const articles = [
			...repeat('Big', 'Positif', 40),
			...repeat('Tiny', 'Neutre', 3),
			...repeat('Small', 'Négatif', 12)
		];
		expect(countExcludedNewspapers(articles, 'polarity')).toBe(2);
	});

	it('ignores titles with nothing rated at all', () => {
		const articles = [...repeat('Big', 'Positif', 40), article('Empty', null)];
		expect(countExcludedNewspapers(articles, 'polarity')).toBe(0);
	});
});

describe('MEASURE_SCALES', () => {
	it('centres polarity on zero and the 1-5 measures on 3', () => {
		expect(MEASURE_SCALES.polarity.neutral).toBe(0);
		expect(MEASURE_SCALES.subjectivity.neutral).toBe(3);
		expect(MEASURE_SCALES.centrality.neutral).toBe(3);
	});
});

describe('proportion measures', () => {
	it('code polarity as a side of neutral, leaving Non applicable out', () => {
		const positive = article('J', { polarite: 'Très positif' });
		const negative = article('J', { polarite: 'Négatif' });
		const neutral = article('J', { polarite: 'Neutre' });
		expect(getMeasureValue(positive, 'positive')).toBe(1);
		expect(getMeasureValue(negative, 'positive')).toBe(0);
		expect(getMeasureValue(negative, 'negative')).toBe(1);
		expect(getMeasureValue(neutral, 'net')).toBe(0);
		expect(getMeasureValue(negative, 'net')).toBe(-1);
		expect(getMeasureValue(article('J', { polarite: 'Non applicable' }), 'negative')).toBeNull();
		expect(isProportionMeasure('negative')).toBe(true);
		expect(isProportionMeasure('polarity')).toBe(false);
	});

	it('ranks by share with an asymmetric Wilson interval', () => {
		const articles = [
			...repeat('Few', 'Négatif', 1),
			...repeat('Few', 'Neutre', 29),
			...repeat('Many', 'Négatif', 15),
			...repeat('Many', 'Positif', 15)
		];
		const [few, many] = rankNewspapers(articles, 'negative');
		expect(few.newspaper).toBe('Few');
		expect(few.mean).toBeCloseTo(1 / 30, 10);
		expect(few.low).toBeGreaterThanOrEqual(0);
		// Wilson is asymmetric near zero: more room above than below.
		expect(few.high - few.mean).toBeGreaterThan(few.mean - few.low);
		expect(many.mean).toBe(0.5);
	});

	it('nets positive against negative as a mean sign', () => {
		const articles = [...repeat('J', 'Positif', 20), ...repeat('J', 'Négatif', 10)];
		const [rank] = rankNewspapers(articles, 'net');
		expect(rank.mean).toBeCloseTo(1 / 3, 10);
		expect(rank.low).toBeCloseTo(rank.mean - rank.confidence, 10);
		expect(MEASURE_SCALES.net).toEqual({ min: -1, max: 1, neutral: 0 });
	});

	it('keeps symmetric bounds for the mean measures', () => {
		const [rank] = rankNewspapers(
			[...repeat('J', 'Positif', 20), ...repeat('J', 'Neutre', 10)],
			'polarity'
		);
		expect(rank.high - rank.mean).toBeCloseTo(rank.confidence, 10);
	});
});

describe('rankAcrossModels', () => {
	const model = (a: PolarityValue, b: PolarityValue, c: PolarityValue) => [
		...repeat('A', a, 30),
		...repeat('B', b, 30),
		...repeat('C', c, 30)
	];

	it('ranks the same newspapers in every column, 1 being the highest mean', () => {
		const { rows } = rankAcrossModels(
			[model('Positif', 'Neutre', 'Négatif'), model('Négatif', 'Positif', 'Neutre')],
			'polarity'
		);
		expect(
			rows.map(({ newspaper, ranks, median, range }) => [newspaper, ranks, median, range])
		).toEqual([
			['B', [2, 1], 1.5, 1],
			['A', [1, 3], 2, 2],
			['C', [3, 2], 2.5, 1]
		]);
	});

	it('lets tied means share the better rank', () => {
		const { rows } = rankAcrossModels([model('Positif', 'Positif', 'Neutre')], 'polarity');
		expect(rows.map((row) => row.ranks[0])).toEqual([1, 1, 3]);
	});

	it('leaves out a newspaper one model did not rate enough', () => {
		const { rows, excluded } = rankAcrossModels(
			[
				model('Positif', 'Neutre', 'Négatif'),
				[...repeat('A', 'Neutre', 30), ...repeat('B', 'Neutre', 30), ...repeat('C', 'Neutre', 29)]
			],
			'polarity'
		);
		expect(rows.map((row) => row.newspaper).sort()).toEqual(['A', 'B']);
		// The ranks are recomputed over the shared set, not kept with a hole.
		expect(rows.map((row) => row.ranks[0]).sort()).toEqual([1, 2]);
		expect(excluded).toBe(1);
	});
});
