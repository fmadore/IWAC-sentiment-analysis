/**
 * What the extremes view says about the category it plots. The one-line
 * description used to be looked up under a key derived from the category id,
 * which matched none of the six, so it never appeared; and a category holding
 * 0.4% of the corpus was announced as "0%".
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/svelte';
import { fr } from '#lib/i18n/fr.js';
import type { ExtremeCategory } from '#lib/types/extremeAnalysis.js';

vi.mock('svelte-echarts', async () => ({
	Chart: (await import('../../../mocks/echarts-chart-stub.svelte')).default
}));

const mock = vi.hoisted(() => ({
	extremeState: { filtered: null as unknown, loadState: { status: 'loaded' } }
}));
vi.mock('#lib/stores/index.js', async (importOriginal) => ({
	...(await importOriginal<typeof import('#lib/stores/index.js')>()),
	extremeState: mock.extremeState,
	retryCurrentExtremeAnalysis: vi.fn()
}));

import KeywordFrequencyChart from './KeywordFrequencyChart.svelte';

const DESCRIPTIONS: Record<ExtremeCategory, string> = {
	subjectivity_extreme_high: fr.extremeAnalysis.descriptions.subjectivityHigh,
	subjectivity_extreme_low: fr.extremeAnalysis.descriptions.subjectivityLow,
	polarity_very_negative: fr.extremeAnalysis.descriptions.polarityNegative,
	polarity_very_positive: fr.extremeAnalysis.descriptions.polarityPositive,
	centrality_very_central: fr.extremeAnalysis.descriptions.centralityHigh,
	centrality_not_central: fr.extremeAnalysis.descriptions.centralityLow
};
const categories = Object.keys(DESCRIPTIONS) as ExtremeCategory[];

/** Every category holds 45 of the corpus's 12,348 articles. */
beforeEach(() => {
	const articles = Array.from({ length: 45 }, (_, index) => ({ id: String(index) }));
	mock.extremeState.filtered = {
		analysis: Object.fromEntries(
			categories.map((category) => [
				category,
				{ articles, subject: { Hadj: 12, Ramadan: 7 }, spatial: {} }
			])
		),
		statistics: { total_articles: 12348 }
	};
});

afterEach(cleanup);

const show = (selectedCategory: ExtremeCategory) =>
	render(KeywordFrequencyChart, {
		props: { selectedCategory, selectedKeywordType: 'subject', showTopN: 10 }
	});

describe('KeywordFrequencyChart', () => {
	it.each(categories)('describes %s', (category) => {
		show(category);
		expect(screen.getByText(DESCRIPTIONS[category])).toBeTruthy();
	});

	it('gives a small share with one decimal, in the subtitle and below the chart', () => {
		const { container } = show('polarity_very_negative');
		const shares = container.textContent?.match(/0,4\s%/g) ?? [];
		expect(shares.length).toBeGreaterThanOrEqual(2);
		expect(container.textContent).not.toMatch(/(?<![\d,])0\s%/);
	});

	it('does not repeat the keyword-count control under the chart', () => {
		const { container } = show('polarity_very_negative');
		const terms = [...container.querySelectorAll('.category-size dt')].map((dt) => dt.textContent);
		expect(terms).toEqual([fr.extremeAnalysis.articleCount, fr.extremeAnalysis.shareOfCorpus]);
	});
});
