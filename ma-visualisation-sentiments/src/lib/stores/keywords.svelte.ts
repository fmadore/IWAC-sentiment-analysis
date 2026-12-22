/**
 * Keywords State Module
 *
 * The subject and place keywords of every article, as two vocabularies and an
 * edge list. One file serves every model: a keyword describes the article, not
 * a rating, so the views that need keywords join it to the scores in memory.
 */

import { fetchDataFile } from '#lib/data/fetchData.js';
import { createResource, type ResourceState } from '#lib/data/resource.svelte.js';
import { parseKeywordsPayload } from '#lib/data/validation.js';
import type { KeywordsPayload } from '#lib/types/data.js';

/** Always published, so a 404 is a failure here, not an absence. */
const keywordsResource = createResource<'keywords', KeywordsPayload>(
	async (_key, fetchFunction) => {
		const response = await fetchDataFile('/data/iwac_keywords.json', fetchFunction);
		if (!response.ok) {
			throw new Error(`Failed to load the keyword file: ${response.status} ${response.statusText}`);
		}
		return parseKeywordsPayload(await response.json());
	}
);

/** Load the keyword file. Idempotent; never retries a failure unasked. */
export const loadKeywords = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	keywordsResource.ensure('keywords', fetchFunction);

export const retryKeywords = (fetchFunction: typeof fetch = fetch): Promise<void> =>
	keywordsResource.retry('keywords', fetchFunction);

export const keywordState = {
	get loadState(): ResourceState<KeywordsPayload> {
		return keywordsResource.state('keywords');
	},
	/** The payload, or null until it is ready. */
	get payload(): KeywordsPayload | null {
		return keywordsResource.data('keywords');
	}
};
