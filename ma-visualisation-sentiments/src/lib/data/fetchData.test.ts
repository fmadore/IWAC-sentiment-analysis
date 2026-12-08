import { describe, expect, it, vi } from 'vitest';
import { fetchDataFile, timeoutSignal } from './fetchData.js';
import { fetchJSON, fetchOptionalJSON } from './articleRepository.js';

/** A fetch that never answers unless its signal aborts, like a stalled connection. */
function stalledFetch() {
	return vi.fn(
		(_input: RequestInfo | URL, init?: RequestInit) =>
			new Promise<Response>((_resolve, reject) => {
				init?.signal?.addEventListener('abort', () => reject(init.signal?.reason));
			})
	) as unknown as typeof fetch;
}

describe('fetchDataFile', () => {
	it('turns a stalled request into a timeout error', async () => {
		await expect(fetchDataFile('/data/x.json', stalledFetch(), 10)).rejects.toMatchObject({
			name: 'TimeoutError'
		});
	});

	it('passes the timeout through the shared JSON helpers', async () => {
		const fetchFunction = stalledFetch();
		// Neither settles; the 60 s timers are unref'd and do not hold the run open.
		void fetchJSON('/data/x.json', fetchFunction).catch(() => {});
		void fetchOptionalJSON('/data/y.json', fetchFunction).catch(() => {});
		const signals = vi.mocked(fetchFunction).mock.calls.map(([, init]) => init?.signal);
		expect(signals).toHaveLength(2);
		for (const signal of signals) {
			expect(signal).toBeInstanceOf(AbortSignal);
			expect(signal?.aborted).toBe(false);
		}
	});
});

describe('timeoutSignal', () => {
	it('aborts with the caller signal before the timeout', () => {
		const controller = new AbortController();
		const signal = timeoutSignal(60_000, controller.signal);
		expect(signal.aborted).toBe(false);
		controller.abort();
		expect(signal.aborted).toBe(true);
	});
});
