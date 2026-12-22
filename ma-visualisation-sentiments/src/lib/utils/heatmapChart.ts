/**
 * The labelled heatmap cell shared by the matrices (model agreement, newspaper
 * ranks, polarity against subjectivity): a figure printed on a cell tinted by
 * `sequentialShareRamp`, outlined in the surface colour so neighbours of one
 * shade stay apart.
 */
import type { HeatmapSeriesOption } from 'echarts';
import { chartColors, CHART_FONT_FLOOR } from './chartTheme';

/**
 * Where on the ramp (0 to 1) the figure changes from light to dark ink. The
 * two inks are 17:1 apart, so at the shade halfway between them neither can do
 * better than 4.1:1; everywhere else the figure clears 4.5:1.
 */
const DARK_INK_FROM = 0.52;

export interface HeatmapCell {
	value: number[];
	label?: { color: string };
}

/** One cell, its figure in the ink that reads on that shade of the ramp. */
export function heatmapCell(value: number[], shade: number): HeatmapCell {
	return shade >= DARK_INK_FROM
		? { value, label: { color: chartColors.background.dark } }
		: { value };
}

/** Series settings for cells whose figure is `text(value)`. */
export function labelledCells(
	text: (value: number[]) => string,
	{ show = true }: { show?: boolean } = {}
): Pick<HeatmapSeriesOption, 'type' | 'label' | 'itemStyle' | 'emphasis'> {
	return {
		type: 'heatmap',
		label: {
			show,
			formatter: (params) => text(params.value as number[]),
			fontFamily: '"JetBrains Mono", ui-monospace, monospace',
			fontSize: CHART_FONT_FLOOR,
			color: chartColors.text.primary
		},
		itemStyle: { borderColor: chartColors.background.dark, borderWidth: 1 },
		emphasis: { itemStyle: { borderColor: chartColors.border.strong, borderWidth: 2 } }
	};
}
