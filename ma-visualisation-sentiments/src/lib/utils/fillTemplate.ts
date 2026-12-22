/**
 * Fill a catalogue sentence's `{placeholders}`. Every occurrence is replaced,
 * and values go in verbatim: `String.replace` with a string would read `$&`
 * in one as a pattern.
 */
export function fillTemplate(template: string, values: Readonly<Record<string, string>>): string {
	return template.replace(/\{(\w+)\}/g, (placeholder, key: string) => values[key] ?? placeholder);
}
