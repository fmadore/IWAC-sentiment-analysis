/**
 * The clear button removes itself. Focus on a removed element falls back to
 * <body>, so the card hands it to the group the button cleared.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { fr } from '#lib/i18n/fr.js';
import FilterCard from './FilterCard.svelte';

afterEach(cleanup);

const chips = createRawSnippet(() => ({ render: () => '<button type="button">Benin</button>' }));

describe('FilterCard', () => {
	it('names its chips as one group', () => {
		render(FilterCard, { props: { title: 'Country', chips } });
		const group = screen.getByRole('group', { name: 'Country' });
		expect(group.contains(screen.getByRole('button', { name: 'Benin' }))).toBe(true);
	});

	it('moves focus to the group when the clear button goes away', async () => {
		const view = render(FilterCard, {
			props: {
				title: 'Country',
				chips,
				showClear: true,
				onClear: () => void view.rerender({ showClear: false })
			}
		});
		const clear = screen.getByRole('button', { name: fr.filters.clearAll });
		clear.focus();
		await fireEvent.click(clear);
		await vi.waitFor(() =>
			expect(document.activeElement).toBe(screen.getByRole('group', { name: 'Country' }))
		);
		expect(screen.queryByRole('button', { name: fr.filters.clearAll })).toBeNull();
	});
});
