import { describe, expect, it } from 'vitest';
import { chartColors, sequentialShareRamp } from './chartTheme';
import { heatmapCell } from './heatmapChart';

const channels = (hex: string) =>
	[1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16) / 255);

function luminance(rgb: number[]): number {
	const [r, g, b] = rgb.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
	return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The ramp as zrender paints it: linear in sRGB between evenly spaced stops. */
function shadeAt(position: number): number[] {
	const scaled = position * (sequentialShareRamp.length - 1);
	const from = Math.min(Math.floor(scaled), sequentialShareRamp.length - 2);
	const [a, b] = [sequentialShareRamp[from], sequentialShareRamp[from + 1]].map(channels);
	return a.map((c, i) => c + (b[i] - c) * (scaled - from));
}

describe('heatmapCell', () => {
	it('prints a figure that reads on every shade of the ramp', () => {
		for (let position = 0; position <= 1; position += 0.05) {
			const ink = heatmapCell([], position).label?.color ?? chartColors.text.primary;
			const [light, dark] = [luminance(shadeAt(position)), luminance(channels(ink))].sort(
				(a, b) => b - a
			);
			expect((light + 0.05) / (dark + 0.05), position.toFixed(2)).toBeGreaterThanOrEqual(
				Math.abs(position - 0.5) < 0.07 ? 4 : 4.5
			);
		}
	});
});
