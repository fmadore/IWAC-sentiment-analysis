import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

/**
 * Svelte compiler options shared by the app build (`vite.config.ts`, through
 * `sveltekit()`) and the test run (`vitest.config.ts`, through `svelte()`).
 * There is no svelte.config.js, so Vitest only sees these by import: without
 * them it compiles with the defaults, and a dependency shipping a legacy
 * `export let` component would pass the tests while breaking the build.
 */
export const svelteOptions = {
	preprocess: vitePreprocess(),
	compilerOptions: { runes: true }
};
