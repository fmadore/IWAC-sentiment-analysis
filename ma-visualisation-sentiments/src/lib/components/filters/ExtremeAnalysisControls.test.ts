/**
 * The extremes controls take their values one way from the parent (none of the
 * props is `$bindable`), so a rejected keyword count has to put the current N
 * back in the field itself: otherwise typing 99 left the input showing 99
 * while the chart kept drawing the old count.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import ExtremeAnalysisControls from './ExtremeAnalysisControls.svelte';
import { fr } from '#lib/i18n/fr.js';
import type { ExtremeAnalysisData, ExtremeArticle } from '#lib/types/extremeAnalysis.js';
import {
	denormalizeExtremeAnalysis,
	filterExtremeAnalysisData
} from '#lib/utils/extremeAnalysis.js';

const extremeMock = vi.hoisted(() => ({
	extremeState: { filtered: null as ExtremeAnalysisData | null }
}));
vi.mock('#lib/stores/index.js', () => extremeMock);

afterEach(() => {
	cleanup();
	extremeMock.extremeState.filtered = null;
});

function setup(showTopN = 10) {
	const onTopNChange = vi.fn();
	const onCategoryChange = vi.fn();
	const view = render(ExtremeAnalysisControls, {
		props: {
			selectedCategory: 'polarity_very_negative',
			selectedKeywordType: 'subject',
			showTopN,
			onCategoryChange,
			onKeywordTypeChange: vi.fn(),
			onTopNChange
		}
	});
	const input = screen.getByLabelText(fr.extremeAnalysis.numberOfKeywords) as HTMLInputElement;
	return { ...view, input, onTopNChange, onCategoryChange };
}

describe('ExtremeAnalysisControls keyword count', () => {
	it('emits an in-range integer', async () => {
		const { input, onTopNChange } = setup();
		await fireEvent.change(input, { target: { value: '15' } });
		expect(onTopNChange).toHaveBeenCalledExactlyOnceWith(15);
	});

	it.each(['99', '4', '7.5', ''])(
		'resets %j to the current count without emitting',
		async (raw) => {
			const { input, onTopNChange } = setup(10);
			await fireEvent.change(input, { target: { value: raw } });
			expect(onTopNChange).not.toHaveBeenCalled();
			expect(input.value).toBe('10');
		}
	);

	it('shows the count the parent passes down', async () => {
		const { input, rerender } = setup(10);
		expect(input.value).toBe('10');
		await rerender({ showTopN: 20 });
		expect(input.value).toBe('20');
	});
});

describe('ExtremeAnalysisControls category', () => {
	it('reflects the selected category and emits a change', async () => {
		const { onCategoryChange } = setup();
		const select = screen.getByLabelText(fr.extremeAnalysis.selectCategory) as HTMLSelectElement;
		expect(select.value).toBe('polarity_very_negative');
		await fireEvent.change(select, { target: { value: 'centrality_very_central' } });
		expect(onCategoryChange).toHaveBeenCalledExactlyOnceWith('centrality_very_central');
	});
});

describe('ExtremeAnalysisControls category share (#247)', () => {
	/**
	 * Togo: 150 articles in the corpus, 85 of them low-subjectivity, plus 30
	 * high-subjectivity ones. The share is 85 / 150 = 57%, not 85 over the 115
	 * Togolese articles that happen to fall in a category (74%).
	 */
	function payload(): ExtremeAnalysisData {
		const articles: Record<string, ExtremeArticle> = {};
		const make = (from: number, count: number, country: string, newspaper: string) =>
			Array.from({ length: count }, (_, i) => {
				const id = String(from + i);
				articles[id] = {
					id,
					title: id,
					country,
					newspaper,
					pub_date: '2020-01-01',
					subject_keywords: [],
					spatial_keywords: []
				};
				return id;
			});
		const low = [...make(1, 85, 'Togo', 'Togo-Presse'), ...make(100, 40, 'Benin', 'La Nation')];
		const high = make(200, 30, 'Togo', 'Togo-Presse');
		const category = (article_ids: string[]) => ({
			subject: {},
			spatial: {},
			by_country: {},
			by_newspaper: {},
			keywords_by_country: {},
			keywords_by_newspaper: {},
			article_ids
		});
		return denormalizeExtremeAnalysis(
			{
				model: 'luna',
				articles_index: articles,
				analysis: {
					subjectivity_extreme_high: category(high),
					subjectivity_extreme_low: category(low),
					polarity_very_negative: category([]),
					polarity_very_positive: category([]),
					centrality_very_central: category([]),
					centrality_not_central: category([])
				},
				statistics: {
					total_articles: 400,
					subjectivity_high_count: 30,
					subjectivity_low_count: 125,
					polarity_very_negative_count: 0,
					polarity_very_positive_count: 0,
					centrality_very_central_count: 0,
					centrality_not_central_count: 0
				},
				facets: {
					countries: { Togo: 150, Benin: 250 },
					newspapers: { 'Togo-Presse': 150, 'La Nation': 250 }
				}
			} as unknown as Parameters<typeof denormalizeExtremeAnalysis>[0],
			'luna'
		);
	}

	it('divides the category count by the selected country’s corpus size', () => {
		extremeMock.extremeState.filtered = filterExtremeAnalysisData(payload(), ['Togo'], []);
		const { container } = setup();
		const option = container.querySelector('option[value="subjectivity_extreme_low"]');
		expect(option?.textContent).toMatch(/\(85 · 57\s?%\)/);
	});
});
