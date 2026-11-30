/**
 * Issue #249: a failed justification shard used to read as "no sentiment
 * ratings", once per dimension, beside that model's visible ratings. Each side
 * now shows its own load state: an error with a Retry for that model only,
 * loading, or — for a loaded shard with no prose — a no-reason line that does
 * not claim the ratings are missing.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import ComparisonPanel from './ComparisonPanel.svelte';
import { fr } from '#lib/i18n/fr.js';

const stores = vi.hoisted(() => ({
	statuses: {} as Record<string, { status: string; error?: Error }>,
	selected: null as unknown,
	retryJustifications: vi.fn(async () => {})
}));

vi.mock('#lib/stores/index.js', () => ({
	comparisonState: {
		get selected() {
			return stores.selected;
		}
	},
	justificationStatusOf: (datasetId: string) => stores.statuses[datasetId] ?? { status: 'loading' },
	retryJustifications: stores.retryJustifications
}));

afterEach(() => {
	cleanup();
	stores.statuses = {};
	stores.selected = null;
	stores.retryJustifications.mockClear();
});

const props = {
	dimension: 'polarity' as const,
	modelAName: 'GPT-5.6 Luna',
	modelAValue: 'Positif',
	modelAJustification: null,
	modelBName: 'Mistral Small',
	modelBValue: 'Neutre',
	modelBJustification: null
};

const loadError = (model: string) => fr.article.justificationLoadError.replace('{model}', model);

describe('ComparisonPanel justification state', () => {
	it("shows one model's failed shard as an error with a retry, and the other's as loading", async () => {
		stores.statuses = {
			luna: { status: 'error', error: new Error('Failed to fetch: 503') }
			// mistral-small: still loading
		};
		render(ComparisonPanel, {
			props: { ...props, articleId: 2233, modelAId: 'luna', modelBId: 'mistral-small' }
		});

		expect(screen.getByText(loadError('GPT-5.6 Luna'))).toBeTruthy();
		expect(screen.queryByText(loadError('Mistral Small'))).toBeNull();
		expect(screen.getByText(fr.article.justificationLoading)).toBeTruthy();
		expect(screen.queryByText(fr.article.noAnalysisData)).toBeNull();
		expect(screen.queryByText(fr.article.justificationEmpty)).toBeNull();

		// The error is announced, and the retry is a real button for Luna only.
		const status = screen.getByText(loadError('GPT-5.6 Luna')).closest('[role="status"]');
		expect(status).not.toBeNull();
		const retry = screen.getByRole('button', { name: fr.messages.retry });
		await fireEvent.click(retry);
		expect(stores.retryJustifications).toHaveBeenCalledTimes(1);
		expect(stores.retryJustifications).toHaveBeenCalledWith('luna', [2233]);
	});

	it('says a model gave no reason only once its shard has loaded', () => {
		stores.statuses = { luna: { status: 'loaded' }, 'mistral-small': { status: 'loaded' } };
		render(ComparisonPanel, {
			props: {
				...props,
				modelBJustification: 'Le ton reste factuel.',
				articleId: 2233,
				modelAId: 'luna',
				modelBId: 'mistral-small'
			}
		});

		expect(screen.getByText(fr.article.justificationEmpty)).toBeTruthy();
		expect(screen.getByText('Le ton reste factuel.').tagName).toBe('BLOCKQUOTE');
		expect(screen.queryByRole('button')).toBeNull();
		expect(screen.queryByText(fr.article.noAnalysisData)).toBeNull();
	});

	it('falls back to the selected comparison for the ids', async () => {
		stores.selected = {
			article: { 'o:id': 2233 },
			modelAId: 'luna',
			modelBId: 'mistral-small'
		};
		stores.statuses = {
			'mistral-small': { status: 'error', error: new Error('503') },
			luna: { status: 'loaded' }
		};
		render(ComparisonPanel, { props });

		expect(screen.getByText(loadError('Mistral Small'))).toBeTruthy();
		await fireEvent.click(screen.getByRole('button', { name: fr.messages.retry }));
		expect(stores.retryJustifications).toHaveBeenCalledWith('mistral-small', [2233]);
	});
});
