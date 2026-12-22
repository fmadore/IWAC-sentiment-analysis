import { describe, expect, it } from 'vitest';
import {
	countKeywords,
	denormalizeExtremeAnalysis,
	filterExtremeAnalysisData,
	filteredCorpusSize,
	getDistinctiveKeywords,
	getTopKeywords,
	OPPOSITE_CATEGORY
} from './extremeAnalysis';
import type { ExtremeAnalysisData, ExtremeArticle } from '#lib/types/extremeAnalysis.js';

describe('distinctive keyword ranking', () => {
	// "Paix" is the commonest keyword on both sides; "Terrorisme" is rarer but
	// concentrated in the target. Raw counts rank Paix first, the contrast
	// must not.
	const target = { Paix: 100, Terrorisme: 40, Rare: 2 };
	const contrast = { Paix: 400, Terrorisme: 5, Commerce: 80 };

	it('ranks an over-represented keyword above a merely frequent one', () => {
		expect(getTopKeywords(target, 1)[0].keyword).toBe('Paix');
		const ranked = getDistinctiveKeywords(target, contrast, 10, 1);
		expect(ranked[0].keyword).toBe('Terrorisme');
		expect(ranked[0]).toMatchObject({ count: 40, contrastCount: 5 });
		expect(ranked[0].score).toBeGreaterThan(0);
	});

	it('drops keywords under-represented in the target and those below the minimum count', () => {
		const ranked = getDistinctiveKeywords(target, contrast, 10, 5);
		const keywords = ranked.map((row) => row.keyword);
		expect(keywords).not.toContain('Paix');
		expect(keywords).not.toContain('Rare');
		expect(keywords).not.toContain('Commerce');
	});

	it('returns nothing when either side is empty', () => {
		expect(getDistinctiveKeywords({}, contrast)).toEqual([]);
		expect(getDistinctiveKeywords(target, {})).toEqual([]);
	});

	it('pairs every category with the opposite pole of its own scale', () => {
		for (const [category, opposite] of Object.entries(OPPOSITE_CATEGORY)) {
			expect(OPPOSITE_CATEGORY[opposite]).toBe(category);
			expect(opposite.split('_')[0]).toBe(category.split('_')[0]);
		}
	});
});

type RawPayload = Parameters<typeof denormalizeExtremeAnalysis>[0];

/**
 * A small normalized payload in the shipped shape. `low` lists "Intégrisme"
 * in its articles but, like the exporter's top-50 maps, not in its `subject`
 * map, where a keyword outside the top N is simply absent.
 */
function fixture(): ExtremeAnalysisData {
	const articles: Record<string, ExtremeArticle> = {};
	const ids: Record<'high' | 'low', string[]> = { high: [], low: [] };
	let next = 1;
	const add = (
		side: 'high' | 'low',
		country: string,
		newspaper: string,
		subjects: string[],
		times: number
	) => {
		for (let i = 0; i < times; i++) {
			const id = String(next++);
			articles[id] = {
				id,
				title: `Article ${id}`,
				country,
				newspaper,
				pub_date: '2020-01-01',
				subject_keywords: subjects,
				spatial_keywords: [country]
			};
			ids[side].push(id);
		}
	};
	add('high', 'Togo', 'Togo-Presse', ['Intégrisme', 'Paix'], 30);
	add('high', 'Benin', 'La Nation', ['Intégrisme', 'Élections'], 20);
	add('low', 'Togo', 'Togo-Presse', ['Paix'], 60);
	add('low', 'Togo', 'Togo-Presse', ['Intégrisme', 'Paix'], 25);
	add('low', 'Benin', 'La Nation', ['Commerce', 'Élections'], 40);

	const category = (articleIds: string[], subject: Record<string, number>) => ({
		subject,
		spatial: {},
		by_country: {},
		by_newspaper: {},
		keywords_by_country: {},
		keywords_by_newspaper: {},
		article_ids: articleIds
	});
	const empty = category([], {});
	const raw = {
		model: 'luna',
		articles_index: articles,
		analysis: {
			subjectivity_extreme_high: category(ids.high, { Intégrisme: 50, Paix: 30, Élections: 20 }),
			// Truncated like the exporter's top N: Intégrisme (25) is missing.
			subjectivity_extreme_low: category(ids.low, { Paix: 85, Commerce: 40, Élections: 40 }),
			polarity_very_negative: empty,
			polarity_very_positive: empty,
			centrality_very_central: empty,
			centrality_not_central: empty
		},
		statistics: {
			total_articles: 400,
			subjectivity_high_count: 50,
			subjectivity_low_count: 125,
			polarity_very_negative_count: 0,
			polarity_very_positive_count: 0,
			centrality_very_central_count: 0,
			centrality_not_central_count: 0
		},
		facets: {
			countries: { Togo: 150, Benin: 250 },
			newspapers: { 'Togo-Presse': 150, 'La Nation': 200, Autre: 50 }
		}
	} as unknown as RawPayload;
	return denormalizeExtremeAnalysis(raw, 'luna');
}

const HIGH = 'subjectivity_extreme_high';
const LOW = 'subjectivity_extreme_low';

describe('extremes keyword counts (#245)', () => {
	it('counts a keyword missing from one pole’s top-N map from the article records', () => {
		const data = fixture();
		expect(data.analysis[LOW].subject['Intégrisme']).toBe(25);
		expect(data.analysis[HIGH].subject['Intégrisme']).toBe(50);
		const ranked = getDistinctiveKeywords(
			data.analysis[HIGH].subject,
			data.analysis[LOW].subject,
			10,
			1
		);
		const row = ranked.find((r) => r.keyword === 'Intégrisme');
		expect(row).toMatchObject({ count: 50, contrastCount: 25 });
		// Scored against the truncated map, the opposite count read as zero
		// and the score was inflated.
		const truncated = getDistinctiveKeywords(
			{ Intégrisme: 50, Paix: 30, Élections: 20 },
			{ Paix: 85, Commerce: 40, Élections: 40 },
			10,
			1
		).find((r) => r.keyword === 'Intégrisme');
		expect(truncated?.contrastCount).toBe(0);
		expect(row!.score).toBeLessThan(truncated!.score);
	});

	it('gives the same ranking with every country selected as with none', () => {
		const data = fixture();
		const all = filterExtremeAnalysisData(data, Object.keys(data.facets.countries), [])!;
		for (const type of ['subject', 'spatial'] as const) {
			expect(
				getDistinctiveKeywords(all.analysis[HIGH][type], all.analysis[LOW][type], 10, 1)
			).toEqual(getDistinctiveKeywords(data.analysis[HIGH][type], data.analysis[LOW][type], 10, 1));
			expect(getTopKeywords(all.analysis[LOW][type], 10)).toEqual(
				getTopKeywords(data.analysis[LOW][type], 10)
			);
		}
		expect(all.statistics.total_articles).toBe(data.statistics.total_articles);
	});
});

describe('extremes share denominator (#247)', () => {
	it('divides by the selected country’s corpus size, not by articles in a category', () => {
		const data = fixture();
		const togo = filterExtremeAnalysisData(data, ['Togo'], [])!;
		const lowCount = togo.analysis[LOW].articles.length;
		expect(lowCount).toBe(85);
		expect(togo.statistics.total_articles).toBe(data.facets.countries.Togo);
		expect(lowCount / togo.statistics.total_articles).toBeCloseTo(85 / 150);
	});

	it('sums the newspapers’ corpus totals under a newspaper filter', () => {
		const data = fixture();
		expect(filteredCorpusSize(data, [], ['La Nation', 'Autre'])).toBe(250);
		expect(filteredCorpusSize(data, [], [])).toBe(400);
		expect(filteredCorpusSize(data, ['Togo', 'Benin', 'Togo'], [])).toBe(400);
	});

	it('keeps only newspapers published in a selected country when both filters apply', () => {
		const data = fixture();
		expect(filteredCorpusSize(data, ['Togo'], ['Togo-Presse', 'La Nation'])).toBe(150);
		// "Autre" has no indexed article, so its country is unknown: left out.
		expect(filteredCorpusSize(data, ['Benin'], ['La Nation', 'Autre'])).toBe(200);
	});
});

describe('countKeywords', () => {
	it('counts an article once per keyword, however often its record repeats it', () => {
		const article = (id: string, subject_keywords: string[], spatial_keywords: string[]) => ({
			id,
			title: id,
			country: 'Togo',
			newspaper: 'Togo-Presse',
			pub_date: '2001-01-01',
			subject_keywords,
			spatial_keywords
		});
		expect(
			countKeywords([
				article('1', ['Ahmadiyya', 'Ahmadiyya', 'Hadj'], ['Dakar', 'Dakar']),
				article('2', ['Ahmadiyya'], [])
			])
		).toEqual({ subject: { Ahmadiyya: 2, Hadj: 1 }, spatial: { Dakar: 1 } });
	});
});
