/**
 * Whether the next URL write replaces the history entry instead of adding one.
 *
 * Most state changes are the reader's and deserve a Back step. A correction the
 * app makes by itself (a page number past the last page) does not: pushed, Back
 * returns to the bad value, the app corrects it again, and the reader is stuck.
 *
 * A plain variable, not a rune: the URL effect must not re-run because of it.
 */
let pending = false;

/** Call right before the state change that is the app's own correction. */
export function replaceNextURLWrite(): void {
	pending = true;
}

/** Read and clear the request. Only the page's URL-writing effect calls this. */
export function takeReplaceRequest(): boolean {
	const value = pending;
	pending = false;
	return value;
}
