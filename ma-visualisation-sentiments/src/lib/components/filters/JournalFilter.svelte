<!-- Composant JournalFilter.svelte -->
<script lang="ts">
	import { articleState, filterState } from '#lib/stores/index.js';
	import { t } from '#lib/i18n/index.js';
	import FilterCard from '#lib/components/common/FilterCard.svelte';
	import FilterChip from '#lib/components/common/FilterChip.svelte';
	import SearchInput from '#lib/components/common/SearchInput.svelte';
	import { searchKey } from '#lib/utils/sorting.js';

	// Variables locales
	let selectedJournals = $derived(filterState.journals);
	let searchTerm = $state('');
	let showAll = $state(false);
	const INITIAL_DISPLAY_COUNT = 8;

	let journals = $derived(articleState.journals);

	/** Accents and case do not count: « evenement » finds « L’Événement ». */
	const query = $derived(searchKey(searchTerm));
	let filteredJournals = $derived(
		query ? journals.filter((journal) => searchKey(journal).includes(query)) : journals
	);

	/**
	 * Collapsed, the list keeps its first titles and every selected one, so a
	 * filter in force is never out of sight behind "View more".
	 */
	let displayedJournals = $derived(
		showAll || query
			? filteredJournals
			: filteredJournals.filter(
					(journal, index) => index < INITIAL_DISPLAY_COUNT || selectedJournals.includes(journal)
				)
	);
	let hiddenCount = $derived(filteredJournals.length - displayedJournals.length);

	function toggleJournal(journal: string) {
		const updated = selectedJournals.includes(journal)
			? selectedJournals.filter((j) => j !== journal)
			: [...selectedJournals, journal];
		filterState.journals = updated;
	}

	function toggleShowAll() {
		showAll = !showAll;
	}

	function clearAll() {
		filterState.journals = [];
	}
</script>

<FilterCard
	title={$t.filters.journal}
	count={journals.length}
	showClear={selectedJournals.length > 0}
	onClear={clearAll}
>
	{#snippet beforeChips()}
		<!-- Search bar -->
		{#if journals.length > 6}
			<div class="search-container">
				<SearchInput bind:value={searchTerm} placeholder={$t.filters.searchJournals} />
			</div>
		{/if}

		<!-- Results counter -->
		{#if query}
			<div class="results-count">
				{$t.filters.showingJournals}
				{filteredJournals.length}
				{$t.filters.of}
				{journals.length}
			</div>
		{/if}
	{/snippet}

	{#snippet chips()}
		{#each displayedJournals as journal (journal)}
			<FilterChip
				label={journal}
				selected={selectedJournals.includes(journal)}
				onclick={() => toggleJournal(journal)}
			/>
		{/each}
	{/snippet}

	{#snippet footer()}
		<!-- Show more/less button -->
		{#if !query && (showAll ? journals.length > INITIAL_DISPLAY_COUNT : hiddenCount > 0)}
			<button type="button" class="toggle-btn" aria-expanded={showAll} onclick={toggleShowAll}>
				{showAll ? $t.common.viewLess : `${$t.common.viewMore} (+${hiddenCount})`}
			</button>
		{/if}
	{/snippet}
</FilterCard>

<style>
	.search-container {
		margin-bottom: var(--space-3);
	}

	.results-count {
		font-size: var(--font-size-xs);
		color: var(--text-muted);
		margin-bottom: var(--space-2);
	}

	.toggle-btn {
		display: inline-flex;
		align-items: center;
		margin-top: var(--space-2);
		padding: var(--space-1-5) var(--space-3);
		font-size: var(--font-size-xs);
		font-weight: var(--font-weight-medium);
		border-radius: var(--radius-panel);
		cursor: pointer;
		background: transparent;
		border: 1px solid var(--border-default);
		color: var(--text-muted);
		transition:
			background-color var(--timing-fast) var(--easing-default),
			border-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.toggle-btn:hover {
		background: var(--surface-subtle);
		border-color: var(--border-hover);
		color: var(--text-primary);
	}

	/* Reduced motion */
	@media (prefers-reduced-motion: reduce) {
		.toggle-btn {
			transition: none;
		}
	}
</style>
