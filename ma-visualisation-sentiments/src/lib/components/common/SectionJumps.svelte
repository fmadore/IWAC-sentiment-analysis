<!--
  SectionJumps

  A row of buttons that move to the sections of a long view. The sections stay
  on the page rather than behind tabs: links published before this existed open
  the whole view, and a tab would hide part of what they show. It scrolls and
  moves focus itself instead of using `#fragment` links, because the URL store
  owns the address.
-->
<script lang="ts">
	interface SectionJumpsProps {
		label: string;
		sections: ReadonlyArray<{ id: string; label: string }>;
	}

	let { label, sections }: SectionJumpsProps = $props();

	function jump(id: string) {
		const target = document.getElementById(id);
		if (!target) return;
		// Focusable by script only: the next Tab continues from the section.
		target.tabIndex = -1;
		target.scrollIntoView({ block: 'start' });
		target.focus({ preventScroll: true });
	}
</script>

<nav class="section-jumps" aria-label={label}>
	<ul>
		{#each sections as section (section.id)}
			<li>
				<button type="button" onclick={() => jump(section.id)}>{section.label}</button>
			</li>
		{/each}
	</ul>
</nav>

<style>
	.section-jumps {
		margin-bottom: var(--space-6);
		background: var(--app-bg);
		border-bottom: 1px solid var(--border-subtle);
	}

	ul {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-1);
		padding: var(--space-2) 0;
		margin: 0;
		list-style: none;
	}

	button {
		min-height: var(--size-control-md);
		padding: 0 var(--space-2);
		white-space: nowrap;
		background: transparent;
		border: 1px solid transparent;
		border-radius: var(--radius-panel);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
		cursor: pointer;
	}

	button:hover {
		color: var(--text-primary);
		border-color: var(--border-default);
	}

	/* Under the header once there is room; on a phone it wraps to several rows
	   and would cover the charts it leads to. */
	@media (min-width: 1024px) {
		.section-jumps {
			position: sticky;
			top: var(--header-height);
			z-index: var(--z-raised);
		}

		/* One row, so what it covers never exceeds --section-jump-offset. */
		ul {
			flex-wrap: nowrap;
			overflow-x: auto;
		}
	}
</style>
