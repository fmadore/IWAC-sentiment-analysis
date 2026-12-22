/**
 * The horizontal interval plot shared by the two newspaper rankings (mean
 * sentiment, cross-model spread): one row per title, a dot at the estimate and
 * a capped whisker over its 95% interval, read against twin value axes.
 *
 * Whiskers take `low` and `high` as given, so an asymmetric interval (Wilson)
 * is drawn as computed rather than as a half-width around the dot.
 */
import type { CustomSeriesOption, GridComponentOption } from 'echarts';
import { chartColors, getAxisLineStyle, getRowLabelStyle, getSplitLineStyle } from './chartTheme';

export interface IntervalRow {
	/** Row name, as listed on the category axis. */
	label: string;
	/** The point estimate. */
	value: number;
	low: number;
	high: number;
}

/** Half the height of a whisker's end caps, in px. */
const CAP = 4;

/** The part of ECharts' custom-series API the whiskers use. */
interface CoordApi {
	coord: (point: [number, number]) => number[];
}

/** Shapes for one row's whisker; an empty group when the interval has no width. */
export function whiskerShapes(row: IntervalRow | undefined, index: number, api: CoordApi) {
	if (!row || row.high - row.low === 0) return { type: 'group' as const, children: [] };

	const [left, y] = api.coord([row.low, index]);
	const [right] = api.coord([row.high, index]);
	const style = { stroke: chartColors.text.subtle, lineWidth: 1 };
	const line = (x1: number, y1: number, x2: number, y2: number) => ({
		type: 'line' as const,
		shape: { x1, y1, x2, y2 },
		style
	});

	return {
		type: 'group' as const,
		children: [
			line(left, y, right, y),
			line(left, y - CAP, left, y + CAP),
			line(right, y - CAP, right, y + CAP)
		]
	};
}

/** The whisker series. List it before the dots, so they sit on top of it. */
export function intervalWhiskers(rows: readonly IntervalRow[], name: string): CustomSeriesOption {
	return {
		name,
		type: 'custom',
		renderItem: (params, api) =>
			whiskerShapes(rows[params.dataIndex], params.dataIndex, api as unknown as CoordApi),
		data: rows.map((row) => [row.value, row.label]),
		silent: true,
		z: 1
	};
}

/**
 * Two value axes on one scale, bottom and top. The plot runs 30 rows and more,
 * so a single bottom axis scrolls out of view exactly when the reader is
 * looking at the titles they care about. `bottom` and `top` add to one side.
 */
export function twinValueAxes(
	shared: Record<string, unknown>,
	{ bottom, top }: { bottom?: Record<string, unknown>; top?: Record<string, unknown> } = {}
) {
	const axis = { type: 'value' as const, axisLine: getAxisLineStyle(), ...shared };
	return [
		{ ...axis, splitLine: getSplitLineStyle(), ...bottom },
		{ ...axis, position: 'top' as const, splitLine: { show: false }, ...top }
	];
}

/** Category axis naming every row, long names truncated. */
export function intervalRowAxis(rows: readonly IntervalRow[], isMobile: boolean) {
	return {
		type: 'category' as const,
		data: rows.map((row) => row.label),
		axisLabel: getRowLabelStyle(isMobile),
		axisLine: getAxisLineStyle(),
		axisTick: { show: false }
	};
}

export function intervalGrid(isMobile: boolean): GridComponentOption {
	return {
		top: isMobile ? 36 : 28,
		bottom: isMobile ? 40 : 44,
		left: '2%',
		right: isMobile ? '8%' : '6%',
		containLabel: true
	};
}

/** Dot size of the point estimate. */
export const intervalDotSize = (isMobile: boolean) => (isMobile ? 8 : 10);

/** Height that grows with the rows, so they never crush together. */
export function intervalChartHeight(rowCount: number, isMobile: boolean): number {
	return Math.max(280, rowCount * (isMobile ? 20 : 24) + 72);
}
