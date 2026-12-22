/**
 * Three bars, one legend: the table names each verdict once and still gives
 * every count, since the bars themselves are hidden from assistive technology.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/svelte';
import { currentLanguage } from '#lib/i18n/index.js';
import { en } from '#lib/i18n/en.js';
import type { ArbiterV2Statistics } from '#lib/stores/arbiterV2.svelte.js';
import ArbiterV2DimensionVerdicts from './ArbiterV2DimensionVerdicts.svelte';

afterEach(() => {
	cleanup();
	currentLanguage.set('fr');
});

const stats = {
	models: [
		{ modelId: 'luna', name: 'GPT-5.6 Luna', label: 'a' },
		{ modelId: 'gemma', name: 'Gemma 4 31B', label: 'd' }
	],
	dimensions: [
		{ dimension: 'polarity', byModel: { luna: 50, gemma: 30 }, multiple: 15, none: 5 },
		{ dimension: 'subjectivity', byModel: { luna: 10 }, multiple: 90, none: 0 },
		{ dimension: 'centrality', byModel: { luna: 25, gemma: 25 }, multiple: 50, none: 0 }
	]
} as unknown as ArbiterV2Statistics;

describe('ArbiterV2DimensionVerdicts', () => {
	it('names each verdict once and gives its count and share on every dimension', () => {
		currentLanguage.set('en');
		const { container } = render(ArbiterV2DimensionVerdicts, { props: { stats } });

		expect(screen.getAllByText('GPT-5.6 Luna (A)')).toHaveLength(1);
		expect(container.querySelectorAll('.legend')).toHaveLength(0);
		expect(container.querySelectorAll('.bar')).toHaveLength(3);

		const table = screen.getByRole('table', { name: en.arbiterV2.byDimension });
		const row = (name: string) =>
			within(within(table).getByRole('row', { name: new RegExp(`^${name}`) }))
				.getAllByRole('cell')
				.map((cell) => cell.textContent?.replace(/\s+/g, ' ').trim());

		expect(row('GPT-5.6 Luna')).toEqual(['50 50.0%', '10 10.0%', '25 25.0%']);
		expect(row('Gemma')).toEqual(['30 30.0%', '0 0.0%', '25 25.0%']);
		expect(row(en.arbiterV2.none)).toEqual(['5 5.0%', '0 0.0%', '0 0.0%']);
	});
});
