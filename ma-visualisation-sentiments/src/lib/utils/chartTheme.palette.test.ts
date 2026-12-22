/**
 * Guards the one duplication this design system cannot avoid.
 *
 * ECharts (zrender) has no modern-colour-space parser, so `chartTheme.ts`
 * restates the OKLCH sentiment ramps from `app.css` as sRGB hex. That is
 * documented and unavoidable. What was missing is the guard: nothing stopped
 * the two copies disagreeing, and a chart whose green differs from the badge
 * beside it reads to a reader as a claim about the data.
 *
 * Two independent failure modes, two tests:
 *
 *  1. The hex no longer matches the OKLCH it is annotated with — someone
 *     hand-edited a hex, or mis-ran the conversion.
 *  2. The annotated OKLCH is no longer a colour app.css actually defines —
 *     someone retuned a token and left the chart palette behind.
 *
 * Both read `chartTheme.ts` and `app.css` as text on purpose. Importing the
 * module would only compare it against itself.
 *
 * The last two suites check what the palettes are for: that series on screen
 * together can be told apart, and that a sequential ramp gets lighter with the
 * value.
 */

import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { colorDistance, hexToOklab, oklchToHex, parseOklch, type Oklch } from './oklch';
import {
	centralityColors,
	chartColors,
	polarityColors,
	sequentialShareRamp,
	seriesColorPalette
} from './chartTheme';
import { HEATMAP_CENTRALITY_VALUES } from './centralityHeatmap';

const readSource = (relativePath: string) =>
	readFileSync(fileURLToPath(new URL(relativePath, import.meta.url)), 'utf8');

const chartThemeSource = readSource('./chartTheme.ts');
const appCssSource = readSource('../styles/tokens.css');

/** A hex literal in chartTheme.ts annotated with the OKLCH it came from. */
interface AnnotatedColor {
	hex: string;
	oklch: Oklch;
	raw: string;
	line: number;
}

/**
 * Collect every `'#RRGGBB', // oklch(L C h)` pair. The trailing comma is
 * optional — the last entry of each object literal has none.
 */
function collectAnnotatedColors(source: string): AnnotatedColor[] {
	const found: AnnotatedColor[] = [];

	source.split('\n').forEach((text, index) => {
		const match = /'(#[0-9A-Fa-f]{6})',?\s*\/\/\s*(oklch\([^)]*\))/.exec(text);
		if (!match) return;

		const oklch = parseOklch(match[2]);
		if (!oklch) return;

		found.push({ hex: match[1].toUpperCase(), oklch, raw: match[2], line: index + 1 });
	});

	return found;
}

/** Every plain `oklch(L C h)` value app.css declares, keyed for lookup. */
function collectAppCssColors(source: string): Map<string, string[]> {
	const byValue = new Map<string, string[]>();

	for (const match of source.matchAll(/(--[\w-]+):\s*(oklch\([^)]*\))/g)) {
		const oklch = parseOklch(match[2]);
		if (!oklch) continue;

		const key = colorKey(oklch);
		byValue.set(key, [...(byValue.get(key) ?? []), match[1]]);
	}

	return byValue;
}

/** Numeric identity, so `0.7` and `0.70` compare equal. */
const colorKey = ({ l, c, h }: Oklch) => `${l}|${c}|${h}`;

const annotatedColors = collectAnnotatedColors(chartThemeSource);
const appCssColors = collectAppCssColors(appCssSource);

describe('chart palette', () => {
	it('annotates enough of the palette to be worth guarding', () => {
		// A rewrite that dropped the `// oklch(...)` annotations would otherwise
		// make both tests below pass vacuously.
		expect(annotatedColors.length).toBeGreaterThanOrEqual(20);
		expect(appCssColors.size).toBeGreaterThanOrEqual(20);
	});

	it.each(annotatedColors)(
		'chartTheme.ts:$line — $hex is the sRGB translation of $raw',
		({ hex, oklch }) => {
			expect(oklchToHex(oklch)).toBe(hex);
		}
	);

	it('every colour the chart palette claims to mirror is still defined in app.css', () => {
		const orphans = annotatedColors
			.filter(({ oklch }) => !appCssColors.has(colorKey(oklch)))
			.map(({ hex, raw, line }) => `chartTheme.ts:${line} ${hex} ${raw}`);

		// A miss means app.css was retuned and the chart palette was not — the
		// charts and the badges are about to disagree.
		expect(orphans).toEqual([]);
	});
});

describe('categorical series palette', () => {
	/** The largest panel, and one more than the corpus has countries. */
	const together = seriesColorPalette.slice(0, 6);

	it('keeps the first six colours at least 8 apart, pairwise', () => {
		const close = together.flatMap((first, i) =>
			together
				.slice(i + 1)
				.filter((second) => colorDistance(first, second) < 8)
				.map((second) => `${first} / ${second}: ${colorDistance(first, second).toFixed(1)}`)
		);
		expect(close).toEqual([]);
	});

	it('keeps them clear of the polarity reds and greens', () => {
		const { Neutre: _neutral, 'Non applicable': _na, ...poles } = polarityColors;
		for (const series of together) {
			for (const pole of Object.values(poles)) {
				expect(colorDistance(series, pole), `${series} / ${pole}`).toBeGreaterThan(8);
			}
		}
	});
});

describe('sequential visualMap ramps', () => {
	/** A 101-step sample of a ramp, interpolated per sRGB channel as zrender does. */
	function sample(stops: readonly string[]): string[] {
		return Array.from({ length: 101 }, (_, step) => {
			const position = (step / 100) * (stops.length - 1);
			const index = Math.min(Math.floor(position), stops.length - 2);
			const channel = (hex: string, start: number) => parseInt(hex.slice(start, start + 2), 16);
			const mixed = [1, 3, 5].map((start) => {
				const from = channel(stops[index], start);
				const to = channel(stops[index + 1], start);
				return Math.round(from + (to - from) * (position - index));
			});
			return `#${mixed.map((value) => value.toString(16).padStart(2, '0')).join('')}`;
		});
	}

	it.each([
		['agreement matrix', sequentialShareRamp],
		['centrality heatmap', HEATMAP_CENTRALITY_VALUES.map((label) => centralityColors[label])],
		['newspaper timeline', [chartColors.background.dark, seriesColorPalette[0]]]
	] as [string, readonly string[]][])(
		'%s: opaque stops, strictly lighter with the value',
		(_name, stops) => {
			for (const stop of stops) expect(stop).toMatch(/^#[0-9A-F]{6}$/i);

			const lightness = stops.map((stop) => hexToOklab(stop)[0]);
			for (let i = 1; i < lightness.length; i++) {
				expect(lightness[i]).toBeGreaterThan(lightness[i - 1]);
			}

			const ramp = sample(stops).map((hex) => hexToOklab(hex)[0]);
			// Rounding to bytes can repeat a colour; it must never step back.
			for (let i = 1; i < ramp.length; i++) {
				expect(ramp[i]).toBeGreaterThanOrEqual(ramp[i - 1] - 0.002);
			}
		}
	);
});
