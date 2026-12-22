/**
 * Two native range inputs share one track. Where the thumbs meet only the top
 * one can be grabbed, so what matters is that the grabbed one can always move:
 * a pair sitting together (a single-value filter) used to be stuck for mouse
 * and touch, with only the keyboard able to part it.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { fr } from '#lib/i18n/fr.js';
import RangeSlider from './RangeSlider.svelte';

afterEach(cleanup);

function setup(lowValue: number, highValue: number) {
	const onChange = vi.fn();
	const view = render(RangeSlider, { props: { min: 0, max: 5, lowValue, highValue, onChange } });
	return {
		onChange,
		top: () => view.container.querySelector<HTMLElement>('.range-container')?.dataset.top,
		low: screen.getByLabelText(fr.audit.rangeMinimum) as HTMLInputElement,
		high: screen.getByLabelText(fr.audit.rangeMaximum) as HTMLInputElement
	};
}

describe('RangeSlider', () => {
	it('raises the thumb that has room to move', () => {
		expect(setup(0, 0).top()).toBe('high');
		cleanup();
		expect(setup(5, 5).top()).toBe('low');
		cleanup();
		expect(setup(1, 4).top()).toBe('low');
	});

	it.each([
		['up', 5, [3, 5]],
		['down', 1, [1, 3]]
	])('parts a pair pulled %s, whichever input was grabbed', async (_way, value, range) => {
		for (const grabbed of ['low', 'high'] as const) {
			const slider = setup(3, 3);
			await fireEvent.pointerDown(slider[grabbed]);
			await fireEvent.input(slider[grabbed], { target: { value: String(value) } });
			await fireEvent.pointerUp(window);

			expect(slider.onChange).toHaveBeenCalledExactlyOnceWith(...range);
			expect([slider.low.value, slider.high.value].map(Number)).toEqual(range);
			cleanup();
		}
	});

	it('lets the thumbs meet but not cross', async () => {
		const { low, high, onChange } = setup(1, 3);
		await fireEvent.pointerDown(low);
		await fireEvent.input(low, { target: { value: '5' } });
		await fireEvent.change(low);
		expect([low.value, high.value]).toEqual(['3', '3']);
		expect(onChange).toHaveBeenLastCalledWith(3, 3);
	});

	it('keeps the keyboard on the focused thumb', async () => {
		const { low, high } = setup(3, 3);
		await fireEvent.input(low, { target: { value: '4' } });
		expect([low.value, high.value]).toEqual(['3', '3']);
	});
});
