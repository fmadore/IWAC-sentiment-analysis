/**
 * The browser builds generation 2's extremes from the scores and the shared
 * keyword file. The archive's published files were built by
 * `extreme-analysis.py` from the source dataset, so rebuilding them here checks
 * the two languages' category rules against each other on real data.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
import { parseKeywordsPayload } from '#lib/data/validation.js';
import type { Article, DatasetId, SentimentAnalysis } from '#lib/types/data.js';
import type { ExtremeCategory } from '#lib/types/extremeAnalysis.js';
import { buildExtremeAnalysis, denormalizeExtremeAnalysis } from './extremeAnalysis';

const read = (name: string) => JSON.parse(readFileSync(`static/data/${name}`, 'utf8'));
const base: Article[] = read('iwac_articles_base.json');
const keywords = parseKeywordsPayload(read('iwac_keywords.json'));

function articlesOf(model: DatasetId): Article[] {
	const { sentiments } = read(`iwac_sentiment_${model}.json`) as {
		sentiments: Record<string, SentimentAnalysis>;
	};
	return base.map((article) => ({
		...article,
		dataset_id: model,
		sentiment_analysis: sentiments[article['o:id']] ?? null
	}));
}

describe('buildExtremeAnalysis', () => {
	it.each(datasetIdsOf('v1'))('reproduces the published categories of %s', (model) => {
		const published = denormalizeExtremeAnalysis(
			read(`iwac_extreme_analysis_${model}.json`),
			model
		);
		const built = buildExtremeAnalysis(model, articlesOf(model), keywords);
		expect(built.statistics).toEqual(published.statistics);
		expect(built.facets).toEqual(published.facets);
		for (const category of Object.keys(published.analysis) as ExtremeCategory[]) {
			const ids = (data: typeof built) =>
				data.analysis[category].articles.map(({ id }) => String(id)).sort();
			expect(ids(built), category).toEqual(ids(published));
			expect(built.analysis[category].subject, category).toEqual(
				published.analysis[category].subject
			);
		}
	});

	it('keeps two-letter place names, which the older exporter dropped as noise', () => {
		const [model] = datasetIdsOf('v2');
		const built = buildExtremeAnalysis(model, articlesOf(model), keywords);
		const places = Object.values(built.analysis).flatMap(({ spatial }) => Object.keys(spatial));
		expect(places).toContain('Pô');
	});
});
