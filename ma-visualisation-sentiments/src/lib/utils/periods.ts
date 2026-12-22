/**
 * Every period from the first to the last, gaps included.
 *
 * A category axis spaces its entries evenly, so listing only the years that
 * hold articles draws 1966 and 1971 as neighbours and a line between them
 * hides the silence. What a missing period means is the caller's to say: a
 * count of zero collected articles, or no share and no mean at all.
 */
export function periodRange(periods: Iterable<number>, step = 1): number[] {
	const values = [...periods];
	if (!values.length) return [];
	const minimum = values.reduce((a, b) => Math.min(a, b));
	const maximum = values.reduce((a, b) => Math.max(a, b));
	return Array.from(
		{ length: Math.floor((maximum - minimum) / step) + 1 },
		(_, i) => minimum + i * step
	);
}

/** `periodRange` over year strings, for the charts keyed on them. */
export function yearRange(years: Iterable<string>): string[] {
	return periodRange(Array.from(years, Number)).map(String);
}
