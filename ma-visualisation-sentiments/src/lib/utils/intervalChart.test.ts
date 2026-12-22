import { describe, expect, it } from 'vitest';
import {
	intervalChartHeight,
	intervalRowAxis,
	intervalWhiskers,
	twinValueAxes,
	whiskerShapes,
	type IntervalRow
} from './intervalChart';

/** Ten px per unit along x, twenty per row down y. */
const api = { coord: ([x, y]: [number, number]) => [x * 10, y * 20] };
const row: IntervalRow = { label: 'Sidwaya', value: 3, low: 2, high: 7 };

describe('interval whiskers', () => {
	it('spans low to high as given, not a half-width around the estimate', () => {
		const { children } = whiskerShapes(row, 2, api);
		expect(children).toHaveLength(3);
		expect(children[0].shape).toEqual({ x1: 20, y1: 40, x2: 70, y2: 40 });
		expect(children[1].shape).toEqual({ x1: 20, y1: 36, x2: 20, y2: 44 });
		expect(children[2].shape).toEqual({ x1: 70, y1: 36, x2: 70, y2: 44 });
	});

	it('draws nothing for a missing row or an interval without width', () => {
		expect(whiskerShapes(undefined, 0, api).children).toEqual([]);
		expect(whiskerShapes({ ...row, low: 3, high: 3 }, 0, api).children).toEqual([]);
	});

	it('is a silent series under the dots, one datum per row', () => {
		const series = intervalWhiskers([row], '95% CI');
		expect(series).toMatchObject({ type: 'custom', silent: true, z: 1, name: '95% CI' });
		expect(series.data).toEqual([[3, 'Sidwaya']]);
	});
});

describe('interval axes', () => {
	it('puts the same scale at the bottom and the top, with extras on one side', () => {
		const [bottom, top] = twinValueAxes({ min: 0, max: 4 }, { bottom: { name: 'spread' } });
		expect(bottom).toMatchObject({ type: 'value', min: 0, max: 4, name: 'spread' });
		expect(top).toMatchObject({ type: 'value', min: 0, max: 4, position: 'top' });
		expect(top).not.toHaveProperty('name');
	});

	it('labels every row and grows with them', () => {
		expect(intervalRowAxis([row], true).axisLabel).toMatchObject({
			interval: 0,
			overflow: 'truncate'
		});
		expect(intervalChartHeight(2, false)).toBe(280);
		expect(intervalChartHeight(40, false)).toBeGreaterThan(intervalChartHeight(20, false));
	});
});
