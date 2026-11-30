// @vitest-environment jsdom
/**
 * One article, three ways in (#244): the filtered table row, a restored link
 * and a CSV line must report the same measured gaps. A dimension filter used
 * to overwrite the unselected gaps on the filtered rows only, so article 2233
 * read 1 step apart from the table and 4 from its link, and its CSV line gave
 * a subjectivity gap of 0 between scores 4 and 1.
 */
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/svelte';
import type { Article, SentimentAnalysis } from '#lib/types/data.js';
import { currentLanguage } from '#lib/i18n/index.js';
import { downloadCSVFile } from '#lib/utils/csv.js';
import ComparisonCSVExportButton from '#lib/components/ui/ComparisonCSVExportButton.svelte';
import { articleState } from '../articles.svelte';
import { comparisonState } from '../comparison.svelte';
import { applyURLState, handlePendingComparisonArticleSelection } from './actions.svelte';
import { parseURLState } from './parser.svelte';

vi.mock('#lib/stores/index.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/stores/index.js')>()),
	loadJustifications: vi.fn().mockResolvedValue(undefined)
}));
vi.mock('#lib/utils/csv.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/utils/csv.js')>()),
	downloadCSVFile: vi.fn()
}));

function analysis(
	polarite: SentimentAnalysis['polarite'],
	subjectivite_score: number,
	centralite: SentimentAnalysis['centralite_islam_musulmans']
): SentimentAnalysis {
	return {
		polarite,
		polarite_justification: null,
		subjectivite_score,
		subjectivite_justification: null,
		centralite_islam_musulmans: centralite,
		centralite_justification: null
	} as SentimentAnalysis;
}

function article(id: number, sentiment: SentimentAnalysis): Article {
	return {
		'o:id': id,
		'o:title': `Article ${id}`,
		Country: 'Bénin',
		Newspaper: 'Le Matinal',
		journal_source: 'Le Matinal',
		publication_date: '2010-05-01',
		sentiment_analysis: sentiment
	} as Article;
}

afterEach(() => {
	cleanup();
	applyURLState({});
	articleState.updateDatasets('luna', []);
	articleState.updateDatasets('mistral-small', []);
	currentLanguage.set('fr');
});

it('shows the same per-dimension gaps in the table, a restored link and the CSV', async () => {
	// Polarity 1 step apart, subjectivity 4 vs 1, centrality 1 step apart.
	articleState.updateDatasets('luna', [
		article(2233, analysis('Positif', 4, 'Central')),
		article(2234, analysis('Neutre', 3, 'Central'))
	]);
	articleState.updateDatasets('mistral-small', [
		article(2233, analysis('Neutre', 1, 'Secondaire')),
		article(2234, analysis('Neutre', 1, 'Central'))
	]);
	currentLanguage.set('en');
	applyURLState(
		parseURLState(
			new URLSearchParams(
				'view=comparison&pair=luna-mistral-small&dimensions=polarity&comparisonArticleId=2233'
			)
		)
	);

	// The filtered table: 2234 differs only on subjectivity, so polarity drops it.
	const filtered = comparisonState.filtered;
	expect(filtered.map((row) => row.article['o:id'])).toEqual([2233]);
	const tableRow = filtered[0];
	const measured = {
		polarityDiff: 1,
		subjectivityDiff: 3,
		centralityDiff: 1,
		totalDiff: 5
	};
	expect(tableRow.discrepancies).toMatchObject(measured);

	// The restored link.
	handlePendingComparisonArticleSelection();
	const linked = comparisonState.selected;
	expect(linked?.article['o:id']).toBe(2233);
	expect(linked?.discrepancies).toEqual(tableRow.discrepancies);

	// The CSV line.
	const { getByRole } = render(ComparisonCSVExportButton);
	await fireEvent.click(getByRole('button'));
	await waitFor(() => expect(downloadCSVFile).toHaveBeenCalledOnce());
	const [header, line] = vi
		.mocked(downloadCSVFile)
		.mock.calls[0][0].split('\n')
		.map((row) => row.split(','));
	const cell = (name: string) => Number(line[header.indexOf(name)]);
	expect({
		polarityDiff: cell('Polarity steps apart'),
		subjectivityDiff: cell('Subjectivity steps apart'),
		centralityDiff: cell('Centrality steps apart'),
		totalDiff: cell('Total difference')
	}).toEqual(measured);
	// The selection total is its own, labelled column.
	expect(cell('Difference on the selected dimensions (Polarity)')).toBe(1);
});
