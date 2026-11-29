/**
 * `articleState.datasets` is replaced whenever any dataset lands, background
 * prefetch included. The filtered corpus and the journal list must keep their
 * references unless a corpus they read changed, or every chart re-renders once
 * per prefetched model on a cold load.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync } from 'svelte';
import type { Article } from '#lib/types/data.js';
import { articleState } from './articles.svelte';
import { datasetState } from './datasets.svelte';

const article = (id: string, journal: string): Article =>
	({ id, newspaper: journal, country: 'Bénin' }) as unknown as Article;

let cleanup: (() => void) | undefined;
afterEach(() => cleanup?.());

/** Count how often each derivation notifies a dependent effect. */
function track() {
	const runs = { filtered: 0, journals: 0 };
	cleanup = $effect.root(() => {
		$effect(() => {
			void articleState.filtered;
			runs.filtered += 1;
		});
		$effect(() => {
			void articleState.journals;
			runs.journals += 1;
		});
	});
	flushSync();
	return runs;
}

describe('active corpus isolation', () => {
	it('ignores another dataset landing', () => {
		datasetState.selected = 'luna';
		articleState.updateDatasets('luna', [article('1', 'A')]);
		const runs = track();
		const before = articleState.filtered;

		articleState.updateDatasets('qwen', [article('2', 'B')]);
		flushSync();

		expect(runs).toEqual({ filtered: 1, journals: 1 });
		expect(articleState.filtered).toBe(before);
	});

	it('re-derives when the active dataset itself changes', () => {
		datasetState.selected = 'luna';
		articleState.updateDatasets('luna', [article('1', 'A')]);
		const runs = track();

		articleState.updateDatasets('luna', [article('1', 'A'), article('3', 'C')]);
		flushSync();

		expect(runs).toEqual({ filtered: 2, journals: 2 });
		expect(articleState.filtered).toHaveLength(2);
	});
});
