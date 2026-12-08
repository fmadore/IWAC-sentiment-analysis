import { dataUrl } from '#lib/data/release.js';

/**
 * Upper bound on one data request, body included.
 *
 * Without it a stalled connection never settles: the resource stays `loading`
 * for good, and Retry joins the same in-flight promise instead of starting a
 * new request. A timeout turns the hang into an ordinary error, which the
 * resource reports and Retry recovers. It bounds the request, it does not
 * cancel it on navigation: settled responses are still cached as before.
 */
export const DATA_FETCH_TIMEOUT_MS = 60_000;

/** A signal that aborts after `timeoutMs`, or earlier if `signal` aborts first. */
export function timeoutSignal(
	timeoutMs: number = DATA_FETCH_TIMEOUT_MS,
	signal?: AbortSignal
): AbortSignal {
	const timeout = AbortSignal.timeout(timeoutMs);
	return signal ? AbortSignal.any([signal, timeout]) : timeout;
}

/** Fetch a published data file through the release path, bounded in time. */
export function fetchDataFile(
	filePath: string,
	fetchFunction: typeof fetch,
	timeoutMs: number = DATA_FETCH_TIMEOUT_MS
): Promise<Response> {
	return fetchFunction(dataUrl(filePath), { signal: timeoutSignal(timeoutMs) });
}
