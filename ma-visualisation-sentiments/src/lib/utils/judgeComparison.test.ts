import { describe, expect, it } from 'vitest';
import fixture from '#lib/data/judge-comparison-fixtures.json';
import type { DeveloperId } from '#lib/domain/sentimentContract.js';
import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
import type { DatasetId } from '#lib/types/data.js';
import type { ArbiterV2Row } from './arbiterV2';
import {
	dissentOutcomes,
	judgePairMatches,
	judgeSplits,
	ownDeveloperAffinity,
	polarityAgreement,
	sharedPolarities,
	sharedPolaritiesOf,
	type PolarityById
} from './judgeComparison';

const { verdicts, ratings, developers, expected } = fixture;
const shared = sharedPolarities(
	verdicts.first,
	verdicts.second,
	ratings as unknown as Record<DatasetId, PolarityById>
);
const pair = [developers.first, developers.second] as [DeveloperId, DeveloperId];

/** The numbers `test_judge_comparison.py` asserts on the Python side. */
describe('against the cross-language fixture', () => {
	it('gives the same agreement on polarity', () => {
		const agreement = polarityAgreement(shared, 200);
		expect(agreement.articles).toBe(expected.agreement.articles);
		expect(agreement.sameSide.n).toBe(expected.agreement.comparable);
		expect(agreement.sameSide.successes).toBe(expected.agreement.same_sign);
		expect(agreement.kappa.value).toBeCloseTo(expected.agreement.kappa, 10);
		expect(agreement.weightedKappa.value).toBeCloseTo(expected.agreement.weighted_kappa, 10);
	});

	it('gives the same match counts for every model and judge', () => {
		for (const { modelId, rates } of judgePairMatches(shared)) {
			(['first', 'second'] as const).forEach((judge, index) => {
				const counts = expected.match_rates[judge][modelId as 'luna'];
				expect(rates[index]).toMatchObject({ n: counts.rated, successes: counts.matches });
			});
		}
	});

	it('gives the same own-developer difference-in-differences', () => {
		const affinity = ownDeveloperAffinity(shared, pair, 200);
		expect(affinity.controls).toEqual(expected.controls);
		(['first', 'second'] as const).forEach((judge, index) => {
			const actual = affinity.judges[index];
			const figures = expected.affinity[judge];
			expect(actual.ownModels).toEqual(figures.own_models);
			expect(actual.ownGap.value).toBeCloseTo(figures.own_gap, 10);
			expect(actual.controlGap.value).toBeCloseTo(figures.control_gap, 10);
			expect(actual.difference.value).toBeCloseTo(figures.difference_in_differences, 10);
		});
	});
});

describe('bootstrap intervals', () => {
	it('bracket the estimate and are the same on every visit', () => {
		const first = ownDeveloperAffinity(shared, pair, 400);
		expect(ownDeveloperAffinity(shared, pair, 400)).toEqual(first);
		for (const { difference } of first.judges) {
			expect(difference.low!).toBeLessThan(difference.value!);
			expect(difference.high!).toBeGreaterThan(difference.value!);
		}
		const { kappa } = polarityAgreement(shared, 400);
		expect(kappa.low!).toBeLessThan(kappa.value!);
		expect(kappa.high!).toBeGreaterThan(kappa.value!);
	});

	it('call a difference clear only when the interval leaves zero out', () => {
		const ids = Array.from({ length: 60 }, (_, index) => String(index));
		const all = (label: string) => Object.fromEntries(ids.map((id) => [id, label]));
		const split = Object.fromEntries(
			ids.map((id, index) => [id, index % 2 ? 'Positif' : 'Négatif'])
		);
		// The second judge follows Gemma everywhere, against every other model.
		const models = Object.fromEntries(datasetIdsOf('v2').map((id) => [id, all('Positif')]));
		models.gemma = split;
		const { judges } = ownDeveloperAffinity(
			sharedPolarities(all('Positif'), split, models as Record<DatasetId, PolarityById>),
			['anthropic', 'google'],
			200
		);
		expect(judges[1].reading).toBe('above');
		expect(ownDeveloperAffinity(shared, pair, 400).judges.map((judge) => judge.reading)).toEqual([
			'unclear',
			'unclear'
		]);
	});

	it('leave an undefined statistic undefined', () => {
		const empty = sharedPolarities({}, {}, {});
		expect(polarityAgreement(empty).kappa).toEqual({ value: null, low: null, high: null });
		expect(ownDeveloperAffinity(empty, pair).judges[0].difference.value).toBeNull();
	});

	it('refuse two judges from one developer', () => {
		expect(() => ownDeveloperAffinity(shared, ['google', 'google'])).toThrow(/one developer/);
	});
});

/** A joined row holding only what these functions read. */
function row(
	articleId: string,
	judge: string,
	polarities: Partial<Record<DatasetId, string | null>>
): ArbiterV2Row {
	return {
		articleId,
		analyses: Object.fromEntries(
			Object.entries(polarities).map(([id, polarite]) => [id, polarite && { polarite }])
		),
		evaluation: { arbiter: { polarity: { score: judge } } }
	} as unknown as ArbiterV2Row;
}

describe('sharedPolaritiesOf', () => {
	it('keeps the shared articles only, and a missing rating missing', () => {
		const first = [row('1', 'Positif', { luna: 'Positif' }), row('2', 'Neutre', { luna: null })];
		const second = [row('2', 'Neutre', { luna: null }), row('3', 'Positif', { luna: 'Positif' })];
		const result = sharedPolaritiesOf(first, second, ['luna'])!;
		expect(result.ids).toEqual(['2']);
		expect(judgePairMatches(result)[0]).toMatchObject({ gap: null, rates: [{ n: 0 }, { n: 0 }] });
	});

	it('waits for every model rather than comparing half a panel', () => {
		const rows = [row('1', 'Positif', { luna: 'Positif' })];
		expect(sharedPolaritiesOf(rows, rows, ['luna', 'haiku'])).toBeNull();
	});
});

describe('judgeSplits', () => {
	it('lists the articles whose polarities differ, widest first, and marks reversals', () => {
		const first = [
			row('same', 'Positif', {}),
			row('near', 'Positif', {}),
			row('reversal', 'Très positif', {}),
			row('off-scale', 'Non applicable', {}),
			row('alone', 'Positif', {})
		];
		const second = [
			row('same', 'Positif', {}),
			row('near', 'Neutre', {}),
			row('reversal', 'Négatif', {}),
			row('off-scale', 'Neutre', {})
		];
		expect(
			judgeSplits(first, second).map(({ first: { articleId }, gap, opposite }) => [
				articleId,
				gap,
				opposite
			])
		).toEqual([
			['reversal', 3, true],
			['near', 1, false],
			['off-scale', null, false]
		]);
	});
});

describe('dissentOutcomes', () => {
	const PANEL: DatasetId[] = ['luna', 'gemma', 'haiku'];

	it('says where the judge fell when one model stood alone', () => {
		const lone = (id: string, judge: string) =>
			row(id, judge, { luna: 'Positif', gemma: 'Positif', haiku: 'Négatif' });
		const outcomes = dissentOutcomes(
			[
				lone('1', 'Très négatif'),
				lone('2', 'Neutre'),
				lone('3', 'Positif'),
				lone('4', 'Non applicable'),
				// Two against none alone on the negative side, Luna alone on the positive.
				row('5', 'Positif', { luna: 'Positif', gemma: 'Négatif', haiku: 'Négatif' }),
				// No reversal: a neutral reading is not a side.
				row('6', 'Positif', { luna: 'Positif', gemma: 'Neutre', haiku: 'Neutre' })
			],
			PANEL
		)!;
		expect(outcomes.map((outcome) => outcome.modelId)).toEqual(['haiku', 'luna']);
		expect(outcomes[0]).toMatchObject({
			total: 4,
			negative: 4,
			positive: 0,
			upheld: { successes: 1, n: 4 },
			neither: 2,
			against: 1
		});
		expect(outcomes[1]).toMatchObject({ total: 1, positive: 1, upheld: { successes: 1 } });
	});

	it('is null until every model has loaded', () => {
		expect(dissentOutcomes([row('1', 'Positif', { luna: 'Positif' })], PANEL)).toBeNull();
	});
});
