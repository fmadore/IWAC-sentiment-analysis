import { describe, expect, it } from 'vitest';
import { fittedScale, neutralPoint } from './measureDisplay';

describe('fittedScale', () => {
	it('rounds out to the step and keeps the neutral point in view', () => {
		expect(fittedScale('polarity', [0.31, 1.12])).toEqual({ min: 0, max: 1.5 });
		expect(fittedScale('polarity', [-0.28, 0.4])).toEqual({ min: -0.5, max: 0.5 });
		expect(fittedScale('centrality', [3.4, 4.2])).toEqual({ min: 3, max: 4.5 });
		expect(fittedScale('negative', [0.02, 0.3])).toEqual({ min: 0, max: 0.3 });
	});

	it('never leaves the scale, and shows all of it when there is nothing to fit', () => {
		expect(fittedScale('positive', [0.95, 1.02])).toEqual({ min: 0, max: 1 });
		expect(fittedScale('polarity', [])).toEqual({ min: -2, max: 2 });
	});

	it('widens a degenerate all-neutral range by one step so axes never collapse', () => {
		expect(fittedScale('polarity', [0, 0])).toEqual({ min: -0.5, max: 0.5 });
		expect(fittedScale('net', [0, 0])).toEqual({ min: -0.2, max: 0.2 });
		expect(fittedScale('subjectivity', [3, 3])).toEqual({ min: 2.5, max: 3.5 });
		expect(fittedScale('centrality', [3, 3])).toEqual({ min: 2.5, max: 3.5 });
		expect(fittedScale('positive', [0, 0])).toEqual({ min: 0, max: 0.1 });
		expect(fittedScale('negative', [0, 0])).toEqual({ min: 0, max: 0.1 });
	});
});

describe('neutralPoint', () => {
	it('is absent from a one-sided share', () => {
		expect(neutralPoint('negative')).toBeNull();
		expect(neutralPoint('subjectivity')).toBe(3);
	});
});
