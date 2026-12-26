<script lang="ts">
	import { MediaQuery } from 'svelte/reactivity';
	import { t } from '#lib/i18n/index.js';
	import { uiState } from '#lib/stores/index.js';
	import LanguageSwitcher from '#lib/components/ui/LanguageSwitcher.svelte';
	import DatasetPicker from '#lib/components/ui/DatasetPicker.svelte';
	import Drawer from '#lib/components/common/Drawer.svelte';
	import { NAV_SECTIONS } from './navItems';
	import ChevronLeftIcon from '@lucide/svelte/icons/chevron-left';
	import { hasSingleModelPicker, type ViewId } from '#lib/types/data.js';

	// Default expanded on wider desktops where the labels fit and where the
	// flame/gavel/git-compare icons aren't self-explanatory to a researcher.
	// Below 1280 we default to collapsed to preserve chart real estate.
	//
	// This tracks, rather than being read once at mount: the previous
	// `onMount(() => window.innerWidth >= 1280)` meant opening the app wide and
	// dragging the window narrow left a 14rem rail eating a fifth of the
	// viewport, and going the other way never expanded. The fallback is `false`
	// so the prerendered markup is the collapsed rail.
	const wideDesktop = new MediaQuery('min-width: 1280px', false);

	// Once the user has an opinion, the viewport stops having one.
	let userSetSidebar = $state(false);

	$effect(() => {
		if (userSetSidebar) return;
		uiState.sidebarExpanded = wideDesktop.current;
	});

	function change(view: ViewId) {
		uiState.showView(view);
		// Close mobile menu after selection
		if (uiState.mobileMenuOpen) uiState.mobileMenuOpen = false;
	}

	function toggleSidebar() {
		userSetSidebar = true;
		uiState.sidebarExpanded = !uiState.sidebarExpanded;
	}

	const navSections = NAV_SECTIONS;

	// Spelled out rather than indexed, so the catalogue checker sees each key.
	const groupLabels = $derived({
		corpus: $t.navGroups.corpus,
		model: $t.navGroups.model,
		panel: $t.navGroups.panel
	});

	/**
	 * Below 1024px this rail is the mobile drawer, and it absorbs the controls
	 * the header used to carry: the model picker and the language switcher.
	 * They belong here — the dataset is a mode switch over the very views listed
	 * below it, and the drawer has room that a 375px bar does not.
	 */
	const desktop = new MediaQuery('min-width: 1024px', false);
</script>

<Drawer
	open={uiState.mobileMenuOpen}
	onClose={() => (uiState.mobileMenuOpen = false)}
	enabled={!desktop.current}
	label={$t.audit.mainNav}
	element="nav"
	width="var(--sidebar-width-mobile-drawer)"
	class="sidebar"
	data-expanded={uiState.sidebarExpanded}
>
	<!-- Desktop Toggle Button -->
	<button
		class="toggle-btn"
		onclick={toggleSidebar}
		aria-label={uiState.sidebarExpanded ? $t.audit.collapseNav : $t.audit.expandNav}
		aria-expanded={uiState.sidebarExpanded}
		data-expanded={uiState.sidebarExpanded}
	>
		<!-- One glyph, rotated: the rail's width snaps, so the toggle's own
		     transform is the motion that explains the state change. -->
		<span class="toggle-icon">
			<ChevronLeftIcon size={18} />
		</span>
	</button>

	<!-- Mobile only: the model picker, above the views it modifies. -->
	{#if !desktop.current}
		{#if hasSingleModelPicker(uiState.activeView)}<div class="drawer-section">
				<span class="drawer-label">{$t.datasets.availableModels ?? 'Model'}</span>
				<DatasetPicker />
			</div>
		{/if}
	{/if}

	<!-- No role="navigation" on this container: the panel Drawer renders is
	     already a <nav> landmark and a second one is a duplicate. No
	     role="menuitem" on the buttons either — it is invalid without a
	     role="menu" parent and it promises arrow-key navigation this component
	     does not implement. aria-current does the real work.

	     Three labelled sections (VIEW_META's `group`), headed in the drawer's
	     eyebrow voice. On the collapsed desktop rail the heading is kept for
	     assistive technology and a hairline marks the section break instead. -->
	<div class="nav-items">
		{#each navSections as section (section.group)}
			<div class="nav-group" role="group" aria-labelledby="nav-group-{section.group}">
				<span class="drawer-label nav-group-label" id="nav-group-{section.group}">
					{groupLabels[section.group]}
				</span>
				{#each section.items as item (item.id)}
					<button
						class="nav-item"
						data-state={uiState.activeView === item.id ? 'active' : 'inactive'}
						onclick={() => change(item.id)}
						aria-current={uiState.activeView === item.id ? 'page' : undefined}
						title={!uiState.sidebarExpanded ? $t.nav[item.labelKey] || item.id : undefined}
					>
						<span class="nav-icon">
							<item.icon size={20} />
						</span>
						<span class="nav-label">
							{$t.nav[item.labelKey] || item.id}
						</span>
					</button>
				{/each}
			</div>
		{/each}
	</div>

	<!-- Mobile only: language, pinned to the foot of the drawer. -->
	{#if !desktop.current}
		<div class="drawer-footer">
			<span class="drawer-label">{$t.language ?? 'Language'}</span>
			<LanguageSwitcher placement="up" />
		</div>
	{/if}
</Drawer>

<style>
	/* ===== Sidebar =====
	   Two presentations from one component:
	   • < 1024px — the mobile drawer. All of that chrome (fixed panel, scrim,
	     z-index above the scrim, slide transform, focus trap, Escape, scroll
	     lock) belongs to common/Drawer.svelte, shared with the filter rail.
	     This file no longer owns any of it, and the two can no longer disagree
	     about width, shadow or keyboard behaviour the way they used to.
	   • >= 1024px — a permanent fixed rail that the page content margins around
	     (see +layout.svelte). That is what the :global rules below describe;
	     they target the element Drawer renders, which is why they are global.
	     The width snaps: toggling the rail is a user-initiated mode switch, and
	     animating it reflowed the whole main column — and re-measured every
	     ECharts instance under it — on every frame for 220ms. What animates
	     instead is the toggle's own glyph and the labels fading in. */
	@media (min-width: 1024px) {
		:global(.sidebar) {
			display: flex;
			flex-direction: column;
			position: fixed;
			top: 0;
			left: 0;
			z-index: var(--z-sidebar);
			height: 100dvh;
			padding-top: var(--space-4);
			width: var(--sidebar-width-collapsed);
			background: var(--app-bg-elevated);
			border-right: 1px solid var(--border-subtle);
			transform: translateX(0);
		}

		:global(.sidebar[data-expanded='true']) {
			width: var(--sidebar-width-expanded);
		}
	}

	/* ===== Drawer sections (mobile only) =====
	   The controls the header handed over. The drawer is a column: model at the
	   top, the views it modifies below it, language pinned at the foot. */
	.drawer-section {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
		padding: 0 var(--space-3) var(--space-4);
	}

	.drawer-label {
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		font-weight: var(--font-weight-semibold);
		text-transform: uppercase;
		letter-spacing: var(--tracking-wider);
		color: var(--text-muted);
	}

	/* ===== Navigation sections ===== */
	.nav-group {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}

	.nav-group + .nav-group {
		margin-top: var(--space-3);
	}

	.nav-group-label {
		padding: var(--space-1) var(--space-3);
		white-space: nowrap;
	}

	/* Collapsed desktop rail: no room for words. The heading stays in the
	   accessibility tree (clipped, not display:none, so aria-labelledby still
	   names the group) and a hairline marks where one section ends. */
	@media (min-width: 1024px) {
		:global(.sidebar[data-expanded='false']) .nav-group-label {
			position: absolute;
			width: 1px;
			height: 1px;
			overflow: hidden;
			clip-path: inset(50%);
			white-space: nowrap;
		}

		:global(.sidebar[data-expanded='false']) .nav-group + .nav-group {
			padding-top: var(--space-3);
			border-top: 1px solid var(--border-subtle);
		}
	}

	.drawer-footer {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		margin-top: auto;
		padding: var(--space-3);
		border-top: 1px solid var(--border-subtle);
	}

	/* ===== Toggle Button (desktop only) ===== */
	.toggle-btn {
		position: absolute;
		top: var(--space-6);
		right: -0.75rem;
		z-index: 10;
		display: none;
		align-items: center;
		justify-content: center;
		width: var(--size-icon-lg);
		height: var(--size-icon-lg);
		border-radius: var(--radius-hairline);
		background: var(--color-surface-800);
		border: 1px solid var(--border-default);
		color: var(--text-muted);
		cursor: pointer;
		transition:
			background-color var(--timing-fast) var(--easing-default),
			border-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.toggle-btn:hover {
		background: var(--color-surface-700);
		color: var(--text-primary);
		border-color: var(--border-hover);
	}

	/* The chevron is one glyph pointing at where the rail is going. Rotating a
	   wrapper (inline-flex, so the box hugs the glyph and the rotation centres
	   on it) keeps the feedback on the compositor — a Lucide `class` prop would
	   be a prop, not a scoped class, so the span has to be a real element. */
	.toggle-icon {
		display: inline-flex;
		transform: rotate(180deg);
		transition: transform var(--timing-fast) var(--easing-default);
	}

	.toggle-btn[data-expanded='true'] .toggle-icon {
		transform: rotate(0deg);
	}

	@media (min-width: 1024px) {
		.toggle-btn {
			display: flex;
		}
	}

	/* ===== Navigation Items Container ===== */
	.nav-items {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
		padding: var(--space-2) var(--space-3);
		overflow-y: auto;
		flex: 1;
		min-height: 0;
	}

	/* ===== Navigation Item ===== */
	.nav-item {
		position: relative;
		display: flex;
		align-items: center;
		gap: var(--space-3);
		padding: var(--space-2-5) var(--space-3);
		border-radius: var(--radius-panel);
		background: transparent;
		border: 1px solid transparent;
		color: var(--text-muted);
		font-weight: var(--font-weight-medium);
		font-size: var(--font-size-base);
		text-align: left;
		cursor: pointer;
		transition:
			background-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.nav-item:hover {
		background: var(--surface-hover);
		color: var(--text-primary);
	}

	/* Active state: tonal fill with a precise accent rail on the left */
	.nav-item[data-state='active'] {
		background: color-mix(in oklab, var(--color-primary-500) 14%, transparent);
		color: var(--text-primary);
	}

	.nav-item[data-state='active']::before {
		content: '';
		position: absolute;
		left: 0;
		top: 20%;
		bottom: 20%;
		width: 3px;
		border-radius: var(--radius-circle);
		background: var(--color-primary-400);
	}

	.nav-item[data-state='active'] .nav-icon {
		color: var(--color-primary-300);
	}

	/* ===== Icon ===== */
	.nav-icon {
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
		width: var(--size-icon-md);
		height: var(--size-icon-md);
		transition: color var(--timing-fast) var(--easing-default);
	}

	/* ===== Label =====
	   Always visible in the mobile drawer, which is wide enough for it; on the
	   desktop rail it collapses with the rail. Only the opacity animates:
	   `width: 0 -> auto` is not interpolable, so that half of the transition
	   never ran, and now that the rail's width snaps the label has nothing to
	   follow. Expanding therefore fades the labels in; collapsing is instant. */
	/* A label longer than the 14rem rail ("Polarity × subjectivity") wraps
	   onto a second line instead of being clipped mid-word: min-width: 0 lets
	   the flex item shrink below its text, and .nav-item no longer forces
	   nowrap. */
	.nav-label {
		opacity: 1;
		width: auto;
		min-width: 0;
		overflow: hidden;
		line-height: var(--line-height-snug);
		text-wrap: balance;
		transition: opacity var(--timing-normal) var(--easing-default);
	}

	@media (min-width: 1024px) {
		/* nowrap while hidden: a zero-width label would otherwise break after
		   every word and stretch the collapsed rail's items vertically. */
		.nav-label {
			opacity: 0;
			width: 0;
			white-space: nowrap;
		}

		:global(.sidebar[data-expanded='true']) .nav-label {
			opacity: 1;
			width: auto;
			white-space: normal;
		}
	}

	/* ===== Reduced Motion ===== */
	@media (prefers-reduced-motion: reduce) {
		.nav-item,
		.toggle-btn,
		.toggle-icon,
		.nav-label {
			transition: none;
		}
	}
</style>
