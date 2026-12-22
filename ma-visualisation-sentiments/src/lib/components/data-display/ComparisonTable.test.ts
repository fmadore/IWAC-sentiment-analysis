/**
 * Re-sorting the comparison table returns to its first page, as the article
 * and both arbiter tables already did (#232): a new order on page 3 shows rows
 * the reader never asked for.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/svelte';
import type { ComparisonData } from '#lib/types/data.js';
import { currentLanguage } from '#lib/i18n/index.js';
import { en } from '#lib/i18n/en.js';
import { viewOptionsState, defaultViewOptions } from '#lib/stores/view-options.svelte.js';
import ComparisonTable from './ComparisonTable.svelte';

function comparison(id: number): ComparisonData {
	const analysis = {
		polarite: 'Neutre',
		polarite_justification: null,
		subjectivite_score: 3,
		subjectivite_justification: null,
		centralite_islam_musulmans: 'Central',
		centralite_justification: null
	};
	return {
		article: {
			'o:id': id,
			'o:title': `Article ${String(id).padStart(2, '0')}`,
			Newspaper: 'J',
			journal_source: 'J',
			publication_date: '2010-01-01'
		},
		modelA: analysis,
		modelB: analysis,
		discrepancies: { polarityDiff: 0, subjectivityDiff: 0, centralityDiff: 0, totalDiff: id % 7 }
	} as unknown as ComparisonData;
}

const mocks = vi.hoisted(() => ({
	comparisonState: {
		filtered: [] as unknown[],
		selected: null as unknown,
		dimensionSubset: null as string[] | null
	},
	datasetState: {
		pair: 'luna-mistral-small',
		available: [
			{ id: 'luna', name: 'Luna' },
			{ id: 'mistral-small', name: 'Mistral Small' }
		]
	},
	loadJustifications: async () => {}
}));

vi.mock('#lib/stores/index.js', () => mocks);

beforeEach(() => {
	currentLanguage.set('en');
	Object.assign(viewOptionsState, defaultViewOptions());
	mocks.comparisonState.filtered = Array.from({ length: 30 }, (_, i) => comparison(i + 1));
	mocks.comparisonState.dimensionSubset = null;
});

afterEach(() => {
	cleanup();
	currentLanguage.set('fr');
	Object.assign(viewOptionsState, defaultViewOptions());
});

describe('ComparisonTable', () => {
	it.each([
		['Title', 'title'],
		['Total difference', 'discrepancy']
	])('returns to page 1 when sorted by %s', async (label, column) => {
		viewOptionsState.comparisonSize = '10';
		viewOptionsState.comparisonPage = 3;
		render(ComparisonTable);
		expect(viewOptionsState.comparisonPage).toBe(3);

		// The column header's button, not the rows' "Article NN" title buttons.
		const header = screen.getByRole('columnheader', { name: new RegExp(`^${label}`) });
		await fireEvent.click(within(header).getByRole('button'));

		expect(viewOptionsState.comparisonSort).toBe(column);
		expect(viewOptionsState.comparisonPage).toBe(1);
	});

	it('puts the scrolling box back at its top on a new page and a new sort', async () => {
		viewOptionsState.comparisonSize = '10';
		viewOptionsState.comparisonLayout = 'table';
		const { container } = render(ComparisonTable);
		const box = container.querySelector<HTMLElement>('.table-container')!;

		box.scrollTop = 400;
		await fireEvent.click(screen.getByRole('button', { name: en.table.nextPage }));
		expect(viewOptionsState.comparisonPage).toBe(2);
		expect(box.scrollTop).toBe(0);

		box.scrollTop = 400;
		const header = screen.getByRole('columnheader', { name: /^Title/ });
		await fireEvent.click(within(header).getByRole('button'));
		expect(box.scrollTop).toBe(0);
	});

	it('shows measured totals and sorts by the selection total under a dimension subset', () => {
		// Article 01: polarity 1, subjectivity 3 (total 4). Article 02: polarity 2 (total 2).
		const first = comparison(1);
		first.discrepancies = {
			...first.discrepancies,
			polarityDiff: 1,
			subjectivityDiff: 3,
			totalDiff: 4
		};
		const second = comparison(2);
		second.discrepancies = { ...second.discrepancies, polarityDiff: 2, totalDiff: 2 };
		mocks.comparisonState.filtered = [first, second];
		mocks.comparisonState.dimensionSubset = ['polarity'];
		viewOptionsState.comparisonLayout = 'table';
		render(ComparisonTable);

		const rows = screen.getAllByRole('row').slice(2);
		// Largest polarity gap first, though its measured total is the smaller one.
		expect(within(rows[0]).getByText('Article 02')).toBeTruthy();
		expect(within(rows[0]).getByText('2')).toBeTruthy();
		expect(within(rows[0]).getByText('On selection: 2')).toBeTruthy();
		expect(within(rows[1]).getByText('4')).toBeTruthy();
		expect(within(rows[1]).getByText('On selection: 1')).toBeTruthy();
	});

	it('shows no selection total without a dimension subset', () => {
		viewOptionsState.comparisonLayout = 'table';
		render(ComparisonTable);
		expect(screen.queryByText(/^On selection:/)).toBeNull();
	});
});
