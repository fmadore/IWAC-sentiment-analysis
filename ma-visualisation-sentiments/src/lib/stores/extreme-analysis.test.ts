import { afterEach, describe, expect, it } from 'vitest';
import type { Article } from '#lib/types/data.js';
import { articleState } from './articles.svelte';
import { datasetState } from './datasets.svelte';
import { extremeState } from './extreme-analysis.svelte';
import { filterState } from './filters.svelte';
import { keywordState, loadKeywords } from './keywords.svelte';

function makeArticle(id: number, country: string, journal: string): Article {
	return {
		'o:id': id,
		'o:title': `Article ${id}`,
		Country: country,
		Newspaper: journal,
		dataset_id: 'luna',
		sentiment_analysis: {
			polarite: 'Très positif',
			polarite_justification: '',
			centralite_islam_musulmans: 'Très central',
			centralite_justification: '',
			subjectivite_score: 5,
			subjectivite_justification: ''
		}
	};
}

afterEach(() => {
	filterState.countries = [];
	filterState.journals = [];
	articleState.updateDatasets('luna', []);
	articleState.updateDatasets('gemma', []);
});

describe('extremeState', () => {
	it('filters by selected newspapers and does not rebuild when another model loads', async () => {
		datasetState.selected = 'luna';
		if (!keywordState.payload) {
			const payload = {
				subjects: ['Hadj', 'Ramadan'],
				spatial: ['Lomé'],
				articles: { '1': [[0], [0]], '2': [[1], [0]] }
			};
			await loadKeywords(
				async () =>
					({
						ok: true,
						status: 200,
						statusText: 'OK',
						json: async () => payload
					}) as Response
			);
		}
		expect(keywordState.loadState.status).toBe('ready');

		const luna = [makeArticle(1, 'Togo', 'Journal A'), makeArticle(2, 'Togo', 'Journal B')];
		articleState.updateDatasets('luna', luna);

		const initial = extremeState.current;
		expect(initial).not.toBeNull();
		expect(extremeState.filtered?.statistics.total_articles).toBe(2);

		filterState.journals = ['Journal A'];
		expect(extremeState.filtered?.statistics.total_articles).toBe(1);
		expect(extremeState.filtered?.analysis.polarity_very_positive.articles).toHaveLength(1);

		// A background prefetch landing for another model replaces the datasets record
		// but must leave the selected model's derived ExtremeAnalysisData untouched.
		articleState.updateDatasets('gemma', [makeArticle(3, 'Benin', 'Journal C')]);
		expect(extremeState.current).toBe(initial);
	});
});
