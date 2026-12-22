import { describe, expect, it } from 'vitest';
import { periodRange, yearRange } from './periods';

describe('periodRange', () => {
	it('fills the gaps between the first and last period', () => {
		expect(periodRange([1966, 1969])).toEqual([1966, 1967, 1968, 1969]);
		expect(periodRange([1990, 1960], 10)).toEqual([1960, 1970, 1980, 1990]);
	});
	it('is empty for no periods and handles one', () => {
		expect(periodRange([])).toEqual([]);
		expect(yearRange(['2001'])).toEqual(['2001']);
	});
	it('keeps years as strings', () => {
		expect(yearRange(new Set(['2003', '2001']))).toEqual(['2001', '2002', '2003']);
	});
});
