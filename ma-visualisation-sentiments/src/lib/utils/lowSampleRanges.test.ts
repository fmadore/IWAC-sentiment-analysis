import { describe, expect, it } from 'vitest';
import { lowSampleRanges } from './lowSampleRanges';

const years = ['1960', '1961', '1962', '1963', '1964', '1965'];

describe('lowSampleRanges', () => {
	it('gives a lone low-n year a width, up to the years on each side', () => {
		expect(lowSampleRanges(years, ['1962'])).toEqual([['1961', '1963']]);
	});

	it('merges a run of low-n years into one range', () => {
		expect(lowSampleRanges(years, ['1962', '1963'])).toEqual([['1961', '1964']]);
	});

	it('stays inside the axis at both ends', () => {
		expect(lowSampleRanges(years, ['1960', '1965'])).toEqual([
			['1960', '1961'],
			['1964', '1965']
		]);
		expect(lowSampleRanges(years, years)).toEqual([['1960', '1965']]);
	});

	it('keeps separate runs separate, and shades nothing without low-n years', () => {
		expect(lowSampleRanges(years, ['1961', '1963'])).toEqual([
			['1960', '1962'],
			['1962', '1964']
		]);
		expect(lowSampleRanges(years, [])).toEqual([]);
		expect(lowSampleRanges(['1960'], ['1960'])).toEqual([]);
	});
});
