import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/svelte';
import JournalFilter from './JournalFilter.svelte';

const { state, titles } = vi.hoisted(() => {
	const titles = () => Array.from({ length: 16 }, (_, index) => `Le Journal ${index + 1}`);
	return {
		titles,
		state: {
			articleState: { journals: titles() },
			filterState: { journals: [] as string[] }
		}
	};
});
vi.mock('#lib/stores/index.js', () => state);
afterEach(() => {
	cleanup();
	state.filterState.journals = [];
	state.articleState.journals = titles();
});

it('makes all matching journals selectable while searching a collapsed filter', async () => {
	const { container, getByRole } = render(JournalFilter);
	expect(container.querySelectorAll('.filter-chip')).toHaveLength(8);
	await fireEvent.input(getByRole('textbox'), { target: { value: 'le' } });
	expect(container.querySelectorAll('.filter-chip')).toHaveLength(16);
	await fireEvent.click(getByRole('button', { name: 'Le Journal 16' }));
	expect(state.filterState.journals).toEqual(['Le Journal 16']);
	await fireEvent.input(getByRole('textbox'), { target: { value: '' } });
	expect(container.querySelectorAll('.filter-chip')).toHaveLength(8);
});

it('keeps a selected title in sight when the list is collapsed', async () => {
	state.filterState.journals = ['Le Journal 12'];
	const { container, getByRole } = render(JournalFilter);
	expect(container.querySelectorAll('.filter-chip')).toHaveLength(9);
	expect(getByRole('button', { name: 'Le Journal 12' }).getAttribute('aria-pressed')).toBe('true');

	const toggle = container.querySelector('.toggle-btn')!;
	expect(toggle.textContent).toContain('(+7)');
	expect(toggle.getAttribute('aria-expanded')).toBe('false');
	await fireEvent.click(toggle);
	expect(container.querySelectorAll('.filter-chip')).toHaveLength(16);
	expect(toggle.getAttribute('aria-expanded')).toBe('true');
});

it('searches without regard to accents or case', async () => {
	state.articleState.journals = [...titles(), 'L’Événement Précis'];
	const { container, getByRole } = render(JournalFilter);
	await fireEvent.input(getByRole('textbox'), { target: { value: ' evenement prec' } });
	const chips = [...container.querySelectorAll('.filter-chip')].map((chip) =>
		chip.textContent?.trim()
	);
	expect(chips).toEqual(['L’Événement Précis']);
});
