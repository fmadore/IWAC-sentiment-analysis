/**
 * The stretches of a yearly axis to veil because they rest on too few
 * articles, as `[from, to]` year pairs for an ECharts `markArea`.
 *
 * Each run of low-n years is widened by one year on each side. The trend
 * charts put a point on every year and draw straight bands between points, so
 * everything from the previous year's point to the next one's is interpolated
 * from the low-n year. It is also what makes a lone year visible at all: a
 * `[1965, 1965]` range has no width on an axis without a boundary gap, and a
 * category axis rounds half-year bounds.
 */
export function lowSampleRanges(
	years: readonly string[],
	low: readonly string[]
): Array<[string, string]> {
	const sparse = new Set(low);
	const ranges: Array<[string, string]> = [];
	let start = -1;

	const close = (end: number) => {
		const from = Math.max(0, start - 1);
		const to = Math.min(years.length - 1, end + 1);
		// A corpus of one year has no width to shade.
		if (from < to) ranges.push([years[from], years[to]]);
		start = -1;
	};

	years.forEach((year, index) => {
		if (sparse.has(year)) {
			if (start === -1) start = index;
		} else if (start !== -1) {
			close(index - 1);
		}
	});
	if (start !== -1) close(years.length - 1);

	return ranges;
}
