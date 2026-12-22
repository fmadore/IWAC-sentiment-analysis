/**
 * ECharts Theme Configuration
 *
 * Centralized theme configuration for all ECharts components.
 * ECharts cannot read CSS custom properties, so the colours here are hex/rgba
 * copies of tokens.css values, each annotated with the oklch() it came from.
 *
 * This module provides:
 * - Semantic color mappings for sentiment analysis data
 * - Consistent tooltip, legend, and axis styling
 * - Glass morphism effects for chart backgrounds
 * - Responsive font sizing utilities
 */

import type { Language } from '#lib/i18n/index.js';
import { formatNumber, formatPercent } from '#lib/i18n/utils.js';

// =============================================================================
// SEMANTIC COLORS - Using CSS custom property values
// =============================================================================

/**
 * Polarity colors. Diverging red ↔ green ramp through low-chroma blue (neutral).
 * Equal lightness at the poles so 'Très négatif' and 'Très positif' areas read
 * with the same visual weight.
 *
 * NOTE: ECharts (zrender) does not parse modern CSS color spaces — `oklch()`
 * and `color-mix()` both fall back to #000000, which makes hover-brightening
 * turn bars invisible. Every value here is the sRGB-hex translation of the
 * OKLCH tokens in app.css. Source-of-truth conversion script:
 * `scripts/oklch-to-hex.py`.
 */
export const polarityColors = {
	'Très positif': '#00A245', // oklch(0.62 0.18 150)
	Positif: '#5CB572', // oklch(0.70 0.13 150)
	Neutre: '#7E95AD', // oklch(0.66 0.045 250)
	Négatif: '#E97871', // oklch(0.70 0.14 25)
	'Très négatif': '#E64343', // oklch(0.62 0.20 25)
	'Non applicable': '#6E7278' // oklch(0.55 0.01 260)
} as const;

/**
 * Subjectivity colors. Sequential cool→warm ramp by lightness (NOT a rainbow).
 * Score 1 = objective/calm; Score 5 = subjective/loud.
 */
export const subjectivityColors = {
	1: '#7AAEBF', // oklch(0.72 0.06 220)
	2: '#56AFB3', // oklch(0.70 0.085 200)
	3: '#86A468', // oklch(0.68 0.09 130)
	4: '#D2833B', // oklch(0.68 0.13 60)
	5: '#F57050' // oklch(0.70 0.17 35)
} as const;

/**
 * Legacy subjectivity colors mapped by French labels (for backwards compatibility)
 */
export const subjectivityColorsByLabel = {
	Factuel: '#7AAEBF',
	'Plutôt factuel': '#56AFB3',
	Mixte: '#86A468',
	'Plutôt subjectif': '#D2833B',
	Subjectif: '#F57050',
	'Non applicable': '#6E7278'
} as const;

/**
 * Centrality colors. Sequential single-hue amber ramp — more central = brighter.
 * No jump from gray to yellow like before; "more of one variable" reads as one
 * visual variable now.
 */
export const centralityColors = {
	'Non abordé': '#4E4D4A', // oklch(0.42 0.005 80)
	Marginal: '#75674F', // oklch(0.52 0.04 80)
	Secondaire: '#9E8150', // oklch(0.62 0.075 80)
	Central: '#CA9C48', // oklch(0.72 0.115 80)
	'Très central': '#F3B94C' // oklch(0.82 0.14 80)
} as const;

/**
 * Sequential ramp for a share between 0 and 100% (the agreement matrix): the
 * centrality ambers over an opaque dark first step near the card surface.
 *
 * Every stop is opaque and lighter than the one before it. The first stop used
 * to be the heatmap stripe, white at 2% alpha: zrender interpolates the
 * channels and the alpha separately, so the low end passed through light grey
 * and a 9% cell painted brighter than a 22% one. The palette test asserts the
 * order over the interpolated ramp.
 */
export const sequentialShareRamp = [
	'#1A1E25', // oklch(0.235 0.015 260)
	centralityColors['Non abordé'],
	centralityColors.Marginal,
	centralityColors.Secondaire,
	centralityColors.Central,
	centralityColors['Très central']
] as const;

/**
 * Arbiter verdict colors. Reuses comparison-palette steel-blue for model A/B
 * to avoid implying that "model A wins" is positive (green) — verdicts are
 * descriptive, not evaluative. 'both' is the warm arbiter amber; 'neither'
 * is neutral grey.
 */
export const arbiterVerdictColors = {
	model_a: '#6FA5CB', // oklch(0.70 0.08 240)
	model_b: '#CC91DA', // oklch(0.74 0.12 320)
	both: '#E3AD4B', // oklch(0.78 0.13 80)
	neither: '#6E7278' // oklch(0.55 0.01 260)
} as const;

/**
 * Arbiter confidence colors. Stays inside the diverging polarity ramp so a
 * 'low confidence' chart reads with the same visual weight as a 'low signal'
 * sentiment chart elsewhere.
 */
export const arbiterConfidenceColors = {
	high: '#00A245',
	medium: '#E3AD4B',
	low: '#E64343'
} as const;

/**
 * Categorical palette for multi-series charts (models, countries, journals).
 * EXPLICITLY avoids the polarity reds and greens so a journal series can
 * never be confused with a sentiment series. Muted, low-to-medium chroma:
 * categorical encoding shouldn't shout.
 *
 * The first six are the ones on screen together (a six-model panel, the
 * countries), so they are kept at least 8 apart pairwise (OKLab ΔE × 100, a
 * floor `chartTheme.palette.test.ts` asserts). Teal and sea green used to hold
 * positions 2 and 5 at 3.4 apart, so Mistral and Qwen shared a colour.
 */
export const seriesColorPalette = [
	'#6DABDF', // oklch(0.72 0.10 245) steel blue
	'#50BFBE', // oklch(0.74 0.10 195) teal
	'#E3AD4B', // oklch(0.78 0.13 80) amber
	'#C38ECF', // oklch(0.72 0.11 320) muted magenta
	'#F3A3BB', // oklch(0.80 0.10 0) light pink (paler and cooler than polarity red)
	'#938AE4', // oklch(0.68 0.13 287) violet
	'#E7A875', // oklch(0.78 0.10 60) ochre
	'#6EB1BD', // oklch(0.72 0.07 210) slate
	'#C9B773', // oklch(0.78 0.09 95) wheat
	'#D48AAD', // oklch(0.72 0.10 350) muted rose (cooler than polarity red)
	'#84B3CA', // oklch(0.74 0.06 230) pale steel
	'#A0BC86' // oklch(0.76 0.08 130) sage
] as const;

/**
 * A non-colour channel for categorical bar series: one ECharts decal pattern
 * per series position, the first left plain. Six model series in muted hues
 * sit close enough that hue alone is not a reliable key (and not at all for
 * a colour-blind reader); the pattern repeats in the legend swatch, so a bar
 * can be matched to its model by texture. Dark ink at low alpha so the
 * pattern reads on every palette hue without hiding it.
 */
const DECAL_INK = 'rgba(0, 0, 0, 0.32)';
const DECAL_SYMBOLS = ['none', 'rect', 'circle', 'triangle', 'diamond', 'line'] as const;
export function seriesDecal(index: number) {
	const symbol = DECAL_SYMBOLS[index % DECAL_SYMBOLS.length];
	if (symbol === 'none') return undefined;
	return symbol === 'line'
		? {
				symbol: 'rect',
				symbolSize: 1,
				color: DECAL_INK,
				dashArrayX: [1, 0],
				dashArrayY: [2, 5],
				rotation: Math.PI / 4
			}
		: { symbol, symbolSize: 0.5, color: DECAL_INK, dashArrayX: 6, dashArrayY: 6 };
}

// =============================================================================
// CHART STYLING CONSTANTS
// Centralized values for consistent chart styling
// =============================================================================

/**
 * Chart color constants. ECharts (zrender) only parses hex / rgb(a) / hsl(a) /
 * named colors — `oklch()` and `color-mix()` fall back to #000000, which
 * makes hover brightness adjustments turn bars invisible. So everything
 * here is hex / rgba, derived from the OKLCH tokens in app.css via
 * `scripts/oklch-to-hex.py`. Backgrounds and chrome are OPAQUE — tooltip
 * blur was an AI dataviz tell. Text is tinted toward the brand hue (260)
 * so it integrates with the editorial dark surface.
 */
export const chartColors = {
	text: {
		primary: '#F3F5F9', // oklch(0.97 0.005 260)
		secondary: '#D5D7DB', // oklch(0.88 0.005 260)
		muted: '#A9ABAE', // oklch(0.74 0.005 260)
		subtle: '#848689', // oklch(0.62 0.005 260)
		faint: '#4B4D50' // oklch(0.42 0.005 260)
	},
	background: {
		// Opaque editorial tooltip — high contrast, hairline border.
		tooltip: '#13161C', // oklch(0.20 0.012 260)
		dark: '#13161C',
		/** Faint alternating band (heatmap splitArea stripes). */
		stripe: 'rgba(255, 255, 255, 0.02)'
	},
	border: {
		subtle: 'rgba(243, 245, 249, 0.08)',
		light: 'rgba(243, 245, 249, 0.14)',
		medium: 'rgba(243, 245, 249, 0.22)',
		/** High-visibility outline for emphasized marks (heatmap cell hover). */
		strong: 'rgba(255, 255, 255, 0.5)'
	},
	shadow: {
		default: 'rgba(0, 0, 0, 0.35)',
		emphasis: 'rgba(0, 0, 0, 0.45)'
	},
	/** Axis affordances reused across the per-journal bar charts. */
	axis: {
		/** Soft blue band drawn behind the hovered category (axisPointer). */
		pointerShadow: 'rgba(59, 130, 246, 0.08)',
		/** Hue-free axisPointer band used behind the amber keyword bars. */
		pointerShadowNeutral: 'rgba(255, 255, 255, 0.05)',
		/** Hairline tick color on the category axis. */
		tickLine: 'rgba(255, 255, 255, 0.2)'
	},
	/**
	 * Chrome accent for chart UI affordances (DataZoom handle, brush, axis-pointer
	 * highlights). Uses the editorial amber primary so it doesn't collide with
	 * the polarity-neutral blue (which used to be the same #3B82F6 — that was
	 * the bug DataZoom carried).
	 */
	chrome: {
		accent: '#E3AD4B', // oklch(0.78 0.13 80)
		accentSoft: 'rgba(227, 173, 75, 0.22)',
		accentFaint: 'rgba(227, 173, 75, 0.12)'
	}
} as const;

// =============================================================================
// THEME CONFIGURATION HELPERS
// =============================================================================

/** The smallest type anywhere in the app (DESIGN.md, the Eyebrow Rule), charts included. */
export const CHART_FONT_FLOOR = 11;

/**
 * Font size per role and layout, in px. Nothing falls below
 * `CHART_FONT_FLOOR`: a compact chart shows fewer ticks and truncated names,
 * never smaller type.
 */
export function getFontSize(
	isMobile: boolean,
	type: 'title' | 'label' | 'legend' | 'tooltip' = 'label'
): number {
	const sizes = {
		title: { mobile: 12, desktop: 16 },
		label: { mobile: CHART_FONT_FLOOR, desktop: CHART_FONT_FLOOR },
		legend: { mobile: CHART_FONT_FLOOR, desktop: 12 },
		tooltip: { mobile: 12, desktop: 12 }
	};
	return Math.max(CHART_FONT_FLOOR, isMobile ? sizes[type].mobile : sizes[type].desktop);
}

/**
 * Tooltip — opaque editorial panel, no backdrop blur. Tooltips appear *over*
 * chart canvases; blur there read as cheap glass-over-data. FT/Bloomberg
 * tooltips are flat and high-contrast.
 */
export function getTooltipConfig(_isMobile: boolean) {
	return {
		backgroundColor: chartColors.background.tooltip,
		borderColor: chartColors.border.medium,
		borderWidth: 1,
		borderRadius: 6,
		padding: [10, 14],
		textStyle: {
			color: chartColors.text.secondary,
			fontSize: getFontSize(_isMobile, 'tooltip'),
			fontFamily: '"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
		},
		extraCssText: `box-shadow: 0 8px 24px ${chartColors.shadow.emphasis};`
	};
}

/**
 * Common legend configuration
 */
export function getLegendConfig(
	isMobile: boolean,
	orientation: 'horizontal' | 'vertical' = 'horizontal'
) {
	return {
		textStyle: {
			color: chartColors.text.secondary,
			fontSize: getFontSize(isMobile, 'legend'),
			fontFamily: '"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
		},
		type: 'scroll' as const,
		show: true,
		// Keep the legend HORIZONTAL and centered on mobile so callers can anchor it
		// along the BOTTOM (via `bottom`) and the plot keeps the full width. The old
		// behaviour flipped mobile legends to a vertical column pinned to the right,
		// which ate ~40% of the width and squashed the chart. An explicit
		// `orientation` argument is still honoured if a caller needs vertical.
		orient: orientation,
		left: 'center',
		itemWidth: isMobile ? 12 : 20,
		itemHeight: isMobile ? 8 : 12,
		itemGap: isMobile ? 8 : 12,
		pageIconColor: chartColors.text.subtle,
		pageIconInactiveColor: chartColors.text.faint,
		pageTextStyle: {
			color: chartColors.text.subtle
		}
	};
}

/**
 * Common axis line style
 */
export function getAxisLineStyle() {
	return {
		lineStyle: {
			color: chartColors.border.medium,
			width: 1
		}
	};
}

/**
 * Axis pointer configuration for cross-style tooltips
 * Used in line/area charts for precise value display
 */
export function getAxisPointerConfig() {
	return {
		type: 'cross' as const,
		label: {
			backgroundColor: chartColors.background.tooltip,
			borderColor: chartColors.border.medium,
			color: chartColors.text.secondary
		},
		crossStyle: {
			color: chartColors.text.faint
		}
	};
}

/**
 * Common axis label style
 */
export function getAxisLabelStyle(isMobile: boolean) {
	return {
		color: chartColors.text.muted,
		fontSize: getFontSize(isMobile, 'label'),
		fontFamily: '"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
	};
}

/**
 * Label style for a category axis that names every row (newspapers). Long
 * names end in an ellipsis; the row's tooltip carries the full name.
 */
export function getRowLabelStyle(isMobile: boolean) {
	return {
		...getAxisLabelStyle(isMobile),
		interval: 0,
		width: isMobile ? 112 : 200,
		overflow: 'truncate' as const,
		ellipsis: '…'
	};
}

/**
 * Tick density for a horizontal value axis. Five or more numbers do not fit
 * side by side under a phone-width plot and used to print over one another, so
 * the compact layout asks for two intervals, which also lands a 0–100% axis on
 * 0, 50 and 100. Spread at axis level.
 */
export function getHorizontalTicks(isMobile: boolean) {
	return isMobile ? { splitNumber: 2 } : {};
}

/**
 * Common split line style for grid
 */
export function getSplitLineStyle() {
	return {
		lineStyle: {
			color: chartColors.border.subtle,
			type: 'dashed' as const
		}
	};
}

/**
 * Integer count value-axis. The standard y-axis for "number of articles"
 * charts: whole-number ticks only, themed axis/split lines, floored labels.
 * Previously duplicated verbatim across the bar/line chart components.
 *
 * Pass `lang` so the ticks group their thousands like every other number on
 * the page; without it they print bare digits.
 */
export function getCountYAxis(isMobile: boolean, lang?: Language) {
	return {
		type: 'value' as const,
		minInterval: 1,
		axisLine: getAxisLineStyle(),
		splitLine: getSplitLineStyle(),
		axisLabel: {
			...getAxisLabelStyle(isMobile),
			hideOverlap: true,
			formatter: (value: number) =>
				lang ? formatNumber(Math.floor(value), lang) : Math.floor(value).toString()
		}
	};
}

/**
 * Percentage y-axis for 100%-stacked ("share") chart modes. Pinned to 0-100 so
 * the band boundaries stay comparable between years instead of rescaling to
 * whatever the data happens to reach. `lang` localises the ticks (`50 %` in
 * French).
 */
export function getShareYAxis(isMobile: boolean, lang?: Language) {
	return {
		type: 'value' as const,
		min: 0,
		max: 100,
		axisLine: getAxisLineStyle(),
		splitLine: getSplitLineStyle(),
		axisLabel: {
			...getAxisLabelStyle(isMobile),
			hideOverlap: true,
			formatter: (value: number) => (lang ? formatPercent(value / 100, 0, lang) : `${value}%`)
		}
	};
}

/**
 * Common grid configuration
 */
export function getGridConfig(
	isMobile: boolean,
	options?: {
		hasLegendTop?: boolean;
		hasDataZoom?: boolean;
		legendPosition?: 'top' | 'bottom';
	}
) {
	const { hasLegendTop = true, hasDataZoom = false, legendPosition = 'top' } = options || {};

	// Titles live in the DOM (ChartCard's <h2>), not in the canvas, so the top
	// margin only clears a top legend.
	return {
		left: isMobile ? '5%' : '3%',
		right: isMobile ? '5%' : '4%',
		top: isMobile
			? hasLegendTop && legendPosition === 'top'
				? '16%'
				: '8%'
			: hasLegendTop && legendPosition === 'top'
				? '11%'
				: '6%',
		bottom: isMobile
			? hasDataZoom
				? '18%'
				: legendPosition === 'bottom'
					? '25%'
					: '12%'
			: hasDataZoom
				? '15%'
				: legendPosition === 'bottom'
					? '15%'
					: '8%',
		containLabel: true
	};
}

/**
 * DataZoom for time-series charts. Uses the editorial amber chrome accent
 * so the selection band can never be confused with the polarity-neutral
 * series colour (the previous #3B82F6 collision).
 */
export function getDataZoomConfig(isMobile: boolean) {
	return [
		{
			type: 'slider' as const,
			start: 0,
			end: 100,
			bottom: isMobile ? '5%' : '2%',
			height: isMobile ? 18 : 22,
			backgroundColor: chartColors.border.subtle,
			borderColor: chartColors.border.light,
			fillerColor: chartColors.chrome.accentFaint,
			handleStyle: {
				color: chartColors.chrome.accent,
				borderColor: chartColors.chrome.accent,
				borderWidth: 0
			},
			moveHandleStyle: {
				color: chartColors.chrome.accent,
				opacity: 0.6
			},
			emphasis: {
				handleStyle: {
					borderWidth: 0
				}
			},
			textStyle: {
				color: chartColors.text.muted,
				fontFamily: '"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace',
				fontSize: CHART_FONT_FLOOR
			},
			dataBackground: {
				lineStyle: {
					color: chartColors.border.medium,
					width: 1
				},
				areaStyle: {
					color: chartColors.border.subtle
				}
			},
			selectedDataBackground: {
				lineStyle: {
					color: chartColors.chrome.accentSoft
				},
				areaStyle: {
					color: chartColors.chrome.accentFaint
				}
			}
		},
		{
			type: 'inside' as const,
			start: 0,
			end: 100
		}
	];
}

/**
 * Emphasis configuration for focus effects
 */
export function getEmphasisConfig() {
	return {
		focus: 'series' as const,
		blurScope: 'coordinateSystem' as const
	};
}

/**
 * Line series — flat strokes, no drop shadow. Drop shadows on lines were
 * a 2010s polish gesture; investigative line charts are crisp and matte.
 */
export function getLineSeriesStyle(isMobile: boolean, color: string) {
	return {
		lineStyle: {
			width: isMobile ? 1.75 : 2
		},
		symbolSize: isMobile ? 4 : 6,
		symbol: 'circle' as const,
		itemStyle: {
			color,
			borderWidth: 0
		}
	};
}

/**
 * Pie / donut series — flat fills, no shadow on emphasis. Hover signal is
 * a 2px white border on the active slice. Donut radius slightly leaner than
 * the previous 42/72 to leave room for centre labels.
 */
export function getPieSeriesStyle(isMobile: boolean) {
	return {
		radius: ['38%', '70%'],
		center: ['50%', '54%'],
		itemStyle: {
			borderColor: '#0A0D12', // app-bg in hex — slices don't bleed into each other on dark surface
			borderWidth: 1
		},
		label: {
			color: chartColors.text.secondary,
			fontSize: getFontSize(isMobile, 'label'),
			fontFamily: '"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
		},
		labelLine: {
			lineStyle: {
				color: chartColors.border.medium
			}
		},
		emphasis: {
			label: {
				fontWeight: 600 as const
			},
			itemStyle: {
				borderColor: chartColors.text.primary,
				borderWidth: 1.5,
				shadowBlur: 0
			}
		}
	};
}

/**
 * VisualMap configuration for heatmaps. Callers can spread extras on top
 * (e.g. `text`, `pieces`) for discretized legends.
 */
export function getVisualMapConfig(isMobile: boolean, min: number, max: number, colors: string[]) {
	return {
		min,
		max,
		calculable: true,
		orient: 'horizontal' as const,
		left: 'center',
		bottom: '5%',
		textStyle: {
			color: chartColors.text.secondary,
			fontSize: getFontSize(isMobile, 'legend'),
			fontFamily: '"Public Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
		},
		inRange: {
			color: colors
		},
		itemWidth: isMobile ? 15 : 20,
		itemHeight: isMobile ? 100 : 140
	};
}

/**
 * Staggered animation delay for bar series (v6 enhancement)
 * Creates a progressive reveal effect where bars appear sequentially
 */
export function getStaggeredAnimationDelay(baseDelay: number = 30) {
	return {
		animationDuration: 800,
		animationEasing: 'cubicOut' as const,
		animationDelay: (idx: number) => idx * baseDelay
	};
}

/**
 * Universal transition configuration (v6 enhancement)
 * Enables smooth morphing animation when switching between chart types (e.g., bar ↔ pie)
 * Requires UniversalTransition feature to be registered via use()
 */
export function getUniversalTransitionConfig() {
	return {
		universalTransition: {
			enabled: true,
			divideShape: 'clone' as const
		}
	};
}
