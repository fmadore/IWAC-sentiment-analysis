/** How a mean on one of the ranking measures is coloured and written. */

import { centralityColors, polarityColors, subjectivityColors } from '#lib/utils/chartTheme.js';
import {
	isProportionMeasure,
	MEASURE_SCALES,
	type RankingMeasure
} from '#lib/utils/newspaperRanking.js';

const CENTRALITY_STEPS = [
	centralityColors['Non abordé'],
	centralityColors['Marginal'],
	centralityColors['Secondaire'],
	centralityColors['Central'],
	centralityColors['Très central']
];

/** The polarity step a signed value falls in, given where the poles begin. */
function polarityStep(value: number, neutral: number, pole: number): string {
	if (value <= -pole) return polarityColors['Très négatif'];
	if (value < -neutral) return polarityColors['Négatif'];
	if (value <= neutral) return polarityColors['Neutre'];
	if (value < pole) return polarityColors['Positif'];
	return polarityColors['Très positif'];
}

/** Colour a point by where its mean sits on the measure's own scale. */
export function measureColor(measure: RankingMeasure, mean: number): string {
	switch (measure) {
		case 'positive':
			return polarityColors['Positif'];
		case 'negative':
			return polarityColors['Négatif'];
		case 'net':
			return polarityStep(mean, 0.1, 0.5);
		case 'polarity':
			return polarityStep(mean, 0.2, 1);
	}
	const step = Math.min(5, Math.max(1, Math.round(mean)));
	return measure === 'subjectivity'
		? subjectivityColors[step as 1 | 2 | 3 | 4 | 5]
		: CENTRALITY_STEPS[step - 1];
}

/**
 * The point of the scale that is neither favourable nor unfavourable, or null
 * for a one-sided share, which has none.
 */
export function neutralPoint(measure: RankingMeasure): number | null {
	return measure === 'positive' || measure === 'negative' ? null : MEASURE_SCALES[measure].neutral;
}

/**
 * The stretch of the measure's scale the plotted values occupy, rounded out to
 * a readable step and always reaching the neutral point.
 *
 * Group means fill about a quarter of the scale, so drawing all of it squeezed
 * thirty intervals into a band where they could not be told apart. A dot plot
 * encodes position, not length, so an axis that does not start at the end of
 * the scale misstates nothing; the ticks name where it does start.
 */
export function fittedScale(
	measure: RankingMeasure,
	values: readonly number[]
): { min: number; max: number } {
	const { min, max, neutral } = MEASURE_SCALES[measure];
	if (values.length === 0) return { min, max };
	const step = (max - min) / (isProportionMeasure(measure) ? 10 : 8);
	const tidy = (value: number) => Math.round(value * 1e6) / 1e6;
	let lo = tidy(Math.max(min, Math.floor(tidy(Math.min(neutral, ...values) / step)) * step));
	let hi = tidy(Math.min(max, Math.ceil(tidy(Math.max(neutral, ...values) / step)) * step));
	if (lo === hi) {
		lo = tidy(Math.max(min, lo - step));
		hi = tidy(Math.min(max, hi + step));
	}
	return { min: lo, max: hi };
}
