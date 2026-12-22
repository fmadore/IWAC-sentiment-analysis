/**
 * The chart type floor and the locale-aware value axes. DESIGN.md's Eyebrow
 * Rule puts the smallest type in the app at 11px; compact charts used to ask
 * for 9 and 10.
 */
import { describe, expect, it } from 'vitest';
import {
	CHART_FONT_FLOOR,
	getAxisLabelStyle,
	getCountYAxis,
	getDataZoomConfig,
	getFontSize,
	getHorizontalTicks,
	getLegendConfig,
	getPieSeriesStyle,
	getRowLabelStyle,
	getShareYAxis,
	getTooltipConfig,
	getVisualMapConfig
} from './chartTheme';

describe('chart type floor', () => {
	it('is the app floor of 11px', () => {
		expect(CHART_FONT_FLOOR).toBe(11);
	});

	it.each([true, false])('holds for every role (compact: %s)', (isMobile) => {
		for (const role of ['title', 'label', 'legend', 'tooltip'] as const) {
			expect(getFontSize(isMobile, role), role).toBeGreaterThanOrEqual(CHART_FONT_FLOOR);
		}
		for (const size of [
			getAxisLabelStyle(isMobile).fontSize,
			getRowLabelStyle(isMobile).fontSize,
			getLegendConfig(isMobile).textStyle.fontSize,
			getTooltipConfig(isMobile).textStyle.fontSize,
			getPieSeriesStyle(isMobile).label.fontSize,
			getVisualMapConfig(isMobile, 0, 1, []).textStyle.fontSize,
			getDataZoomConfig(isMobile)[0].textStyle?.fontSize
		]) {
			expect(size).toBeGreaterThanOrEqual(CHART_FONT_FLOOR);
		}
	});
});

describe('value axes', () => {
	it('groups thousands in the page language', () => {
		expect(getCountYAxis(false, 'en').axisLabel.formatter(6000)).toBe('6,000');
		expect(getCountYAxis(false, 'fr').axisLabel.formatter(6000)).toMatch(/^6\s000$/);
		expect(getShareYAxis(false, 'en').axisLabel.formatter(50)).toBe('50%');
		expect(getShareYAxis(false, 'fr').axisLabel.formatter(50)).toMatch(/^50\s%$/);
	});

	it('asks for fewer ticks on a compact horizontal axis', () => {
		expect(getHorizontalTicks(true).splitNumber).toBeLessThan(5);
		expect(getHorizontalTicks(false)).toEqual({});
	});
});
