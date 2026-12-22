/**
 * Where a paginated table is read from after its rows change.
 *
 * The tables scroll inside a fixed-height box, and the browser keeps that box
 * where it was: turning to page 2 from the foot of page 1 landed on the foot
 * of page 2. One attachment puts the box back at its top; `revealTable` brings
 * the table itself back on screen when the page bar used was the one below it.
 */
import type { Attachment } from 'svelte/attachments';

/**
 * Scrolls the element to its top whenever something `key` reads changes: the
 * page, its size, the sort order. Runs after the new rows are in the DOM.
 *
 *   <div class="table-container" {@attach resetScrollOn(() => [page, order])}>
 */
export function resetScrollOn(key: () => unknown): Attachment<HTMLElement> {
	return (node) => {
		key();
		node.scrollTop = 0;
	};
}

/**
 * Brings the head of a table back into view, if it has scrolled out of it. The
 * element takes the `.table-anchor` class, whose scroll margin clears the
 * sticky page header.
 */
export function revealTable(anchor: HTMLElement | undefined): void {
	if (!anchor) return;
	const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
	// `nearest`: nothing moves when the head is already on screen, as it is
	// after a click on the page bar at the top.
	anchor.scrollIntoView({ behavior: reduced ? 'instant' : 'smooth', block: 'nearest' });
}
