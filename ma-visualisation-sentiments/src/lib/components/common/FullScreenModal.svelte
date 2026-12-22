<!--
  FullScreenModal Component
  
  A full-screen modal component with glass morphism styling for detailed views.
  Provides a rich, immersive experience for article and comparison details.
  
  Features:
  - Full viewport coverage with glass morphism backdrop
  - Responsive header with title, subtitle, and close button
  - Scrollable content area with custom scrollbar
  - Keyboard navigation (Escape to close)
  - Reduced motion support
  
  Usage:
  <FullScreenModal 
    open={showModal} 
    onClose={() => showModal = false}
    title="Article Details"
    subtitle="Optional subtitle"
  >
    <YourContentComponent />
  </FullScreenModal>
-->
<script lang="ts">
	import CopyLinkButton from '#lib/components/ui/CopyLinkButton.svelte';
	import { t } from '#lib/i18n/index.js';
	import type { Snippet } from 'svelte';
	import XIcon from '@lucide/svelte/icons/x';
	import ArrowLeftIcon from '@lucide/svelte/icons/arrow-left';

	interface FullScreenModalProps {
		/** Whether the modal is open */
		open: boolean;
		/** Callback when the modal should close */
		onClose: () => void;
		/** Title displayed in the header */
		title: string;
		/**
		 * Language of the title when it differs from the interface: `fr` for an
		 * article title, which stays in the corpus language in either interface.
		 */
		titleLang?: string;
		/** Optional subtitle/description */
		subtitle?: string;
		/** Optional header icon snippet */
		headerIcon?: Snippet;
		/** Optional header actions snippet (buttons, badges, etc.) */
		headerActions?: Snippet;
		/** The main content of the modal */
		children: Snippet;
		/** Accent color variant for the header line */
		accentVariant?: 'primary' | 'comparison' | 'extreme' | 'arbiter';
	}

	let {
		open,
		onClose,
		title,
		titleLang,
		subtitle,
		headerIcon,
		headerActions,
		children,
		accentVariant = 'primary'
	}: FullScreenModalProps = $props();

	let dialog = $state<HTMLDialogElement>();
	const titleId = $props.id();
	function containFocus(event: KeyboardEvent) {
		if (event.key !== 'Tab' || !dialog) return;
		const controls = Array.from(
			dialog.querySelectorAll<HTMLElement>(
				'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
			)
		).filter((el) => el.getClientRects().length > 0);
		const first = controls[0],
			last = controls.at(-1);
		if (event.shiftKey && document.activeElement === first) {
			event.preventDefault();
			last?.focus();
		} else if (!event.shiftKey && document.activeElement === last) {
			event.preventDefault();
			first?.focus();
		}
	}
	// Native modality traps focus and makes the background inert. Return focus
	// explicitly because the conditional parent may remove the dialog on close.
	$effect(() => {
		if (open && dialog) {
			const opener = document.activeElement;
			const activeDialog = dialog;
			const previousOverflow = document.body.style.overflow;
			activeDialog.showModal();
			document.body.style.overflow = 'hidden';
			return () => {
				activeDialog.close();
				document.body.style.overflow = previousOverflow;
				if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
			};
		}
	});
</script>

{#if open}
	<dialog
		bind:this={dialog}
		onkeydown={containFocus}
		class="fullscreen-modal"
		aria-labelledby={titleId}
		oncancel={(event) => {
			event.preventDefault();
			onClose();
		}}
	>
		<!-- Glass backdrop -->
		<div class="fs-modal-backdrop" aria-hidden="true"></div>

		<!-- Modal container -->
		<div class="fs-modal-container">
			<!-- Header with accent line -->
			<header class="fs-modal-header" data-accent={accentVariant}>
				<div class="header-content">
					<!-- Back button and title -->
					<div class="header-left">
						<!-- Named for what it does from where it sits ("back to the
						     dashboard"), so it is not a second, identical "Close"
						     beside the X. The visible word hides on phones, hence the
						     aria-label rather than relying on the text. -->
						<button
							type="button"
							class="back-button"
							onclick={onClose}
							title={$t.audit.backToDashboard}
							aria-label={$t.audit.backToDashboard}
						>
							<ArrowLeftIcon size={20} aria-hidden="true" />
							<span class="back-text" aria-hidden="true">{$t.audit.back}</span>
						</button>

						<div class="header-title-group">
							{#if headerIcon}
								<div class="header-icon">
									{@render headerIcon()}
								</div>
							{/if}
							<div class="header-text">
								<!-- h2: the page keeps its one h1; the dialog is named by
								     this heading through aria-labelledby. -->
								<h2 id={titleId} class="fs-modal-title" lang={titleLang}>{title}</h2>
								{#if subtitle}
									<p class="fs-modal-subtitle">{subtitle}</p>
								{/if}
							</div>
						</div>
					</div>

					<!-- Header actions -->
					<div class="header-right">
						<CopyLinkButton />
						{#if headerActions}
							<div class="header-actions">
								{@render headerActions()}
							</div>
						{/if}
						<button
							type="button"
							class="close-button"
							onclick={onClose}
							title={$t.audit.closeModal}
							aria-label={$t.audit.closeModal}
						>
							<XIcon size={24} aria-hidden="true" />
						</button>
					</div>
				</div>
			</header>

			<!-- Scrollable content area. Not a <main>: the page already has one,
			     and a dialog is its own region (named by the h2 above). -->
			<div class="fs-modal-content custom-scrollbar">
				<div class="content-wrapper">
					{@render children()}
				</div>
			</div>
		</div>
	</dialog>
{/if}

<style>
	.fullscreen-modal {
		margin: 0;
		padding: 0;
		border: 0;
		width: 100%;
		height: 100%;
		max-width: none;
		max-height: none;
		color: var(--text-primary);
		position: fixed;
		inset: 0;
		z-index: var(--z-modal);
		display: flex;
		flex-direction: column;
	}

	.fs-modal-backdrop {
		position: absolute;
		inset: 0;
		z-index: 0;
		background: var(--app-bg);
		animation: fadeIn var(--timing-normal) var(--easing-default);
	}

	.fs-modal-container {
		position: relative;
		z-index: 1;
		display: flex;
		flex-direction: column;
		height: 100%;
		width: 100%;
		animation: slideUp var(--timing-normal) var(--easing-default);
	}

	/* Header styles */
	.fs-modal-header {
		position: relative;
		flex-shrink: 0;
		background: var(--surface-card-elevated);
		border-bottom: 1px solid var(--border-subtle);
	}

	/* Accent line variants */
	.fs-modal-header::before {
		content: '';
		position: absolute;
		top: 0;
		left: 0;
		right: 0;
		height: 2px;
		opacity: 0.8;
	}

	.fs-modal-header[data-accent='primary']::before {
		background: var(--accent);
	}

	.fs-modal-header[data-accent='comparison']::before {
		background: var(--sentiment-comparison-light);
	}

	.fs-modal-header[data-accent='extreme']::before {
		background: var(--sentiment-extreme);
	}

	.fs-modal-header[data-accent='arbiter']::before {
		background: var(--sentiment-arbiter);
	}

	.header-content {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-2);
		padding: var(--space-3) var(--space-4);
		max-width: 900px;
		margin: 0 auto;
		width: 100%;
	}

	.header-left {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		min-width: 0;
		flex: 1;
	}

	.back-button {
		display: flex;
		align-items: center;
		justify-content: center;
		gap: var(--space-2);
		min-width: var(--size-control-lg);
		min-height: var(--size-control-lg);
		padding: var(--space-2);
		border-radius: var(--radius-panel);
		background: var(--surface-subtle);
		border: 1px solid var(--border-default);
		color: var(--text-secondary);
		font-size: var(--font-size-base);
		font-weight: var(--font-weight-medium);
		cursor: pointer;
		transition:
			background-color var(--timing-fast) var(--easing-default),
			border-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default),
			transform var(--timing-fast) var(--easing-default);
		flex-shrink: 0;
	}

	.back-button:hover {
		background: var(--surface-hover);
		border-color: var(--border-hover);
		color: var(--text-primary);
		transform: translateX(-2px);
	}

	.back-text {
		display: none;
	}

	.header-title-group {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		min-width: 0;
	}

	.header-icon {
		flex-shrink: 0;
		display: flex;
		align-items: center;
		justify-content: center;
		width: var(--size-control-sm);
		height: var(--size-control-sm);
		border-radius: var(--radius-panel);
		background: color-mix(in oklab, var(--color-primary-500) 14%, transparent);
		border: 1px solid color-mix(in oklab, var(--color-primary-500) 22%, transparent);
	}

	.header-text {
		min-width: 0;
	}

	.fs-modal-title {
		font-size: var(--font-size-base);
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
		line-height: var(--line-height-snug);
		letter-spacing: var(--tracking-snug);
		margin: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.fs-modal-subtitle {
		font-size: var(--font-size-xs);
		color: var(--text-muted);
		margin: var(--space-1) 0 0 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.header-right {
		display: flex;
		align-items: center;
		gap: var(--space-4);
		flex-shrink: 0;
	}

	.header-actions {
		display: flex;
		align-items: center;
		gap: var(--space-2);
	}

	.close-button {
		display: flex;
		align-items: center;
		justify-content: center;
		width: var(--size-control-lg);
		height: var(--size-control-lg);
		border-radius: var(--radius-panel);
		background: var(--surface-subtle);
		border: 1px solid var(--border-default);
		color: var(--text-secondary);
		cursor: pointer;
		transition:
			background-color var(--timing-fast) var(--easing-default),
			border-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.close-button:hover {
		background: color-mix(in oklab, var(--color-error-500) 16%, transparent);
		border-color: color-mix(in oklab, var(--color-error-500) 36%, transparent);
		color: var(--color-error-300);
	}

	/* Content area */
	.fs-modal-content {
		flex: 1;
		overflow-y: auto;
		background: color-mix(in oklab, var(--color-surface-950) 60%, transparent);
	}

	.content-wrapper {
		max-width: 800px;
		margin: 0 auto;
		padding: var(--space-4);
	}

	/* Responsive adjustments. One tier per breakpoint, in ascending order.
	   These used to be three blocks — 640, 1024, then a second 640 — and the
	   last one, coming after the 1024 block, won at every width from 640 up.
	   The shipped look is that last block's, so it is the one kept; the
	   declarations it silently overrode (larger header/content padding at both
	   tiers, a 2xl title at 640) never rendered and are gone. */
	@media (min-width: 640px) {
		.back-text {
			display: inline;
		}

		.header-content {
			padding: var(--space-4) var(--space-6);
			gap: var(--space-4);
		}

		.header-left {
			gap: var(--space-6);
		}

		.back-button {
			padding: var(--space-2) var(--space-3);
		}

		.header-icon {
			width: var(--size-control-lg);
			height: var(--size-control-lg);
		}

		.fs-modal-title {
			font-size: var(--font-size-xl);
		}

		.fs-modal-subtitle {
			font-size: var(--font-size-sm);
		}

		.content-wrapper {
			padding: var(--space-6);
		}
	}

	@media (min-width: 1024px) {
		.content-wrapper {
			max-width: 900px;
		}
	}

	/* Reduced motion */
	@media (prefers-reduced-motion: reduce) {
		.fs-modal-backdrop,
		.fs-modal-container,
		.back-button,
		.close-button {
			animation: none;
			transition: none;
		}
	}

	/* Local on purpose: Svelte scopes keyframe names with the component's hash,
	   so a shared global keyframe would not match these animations. */
	@keyframes fadeIn {
		from {
			opacity: 0;
		}
		to {
			opacity: 1;
		}
	}

	@keyframes slideUp {
		from {
			opacity: 0;
			transform: translateY(10px);
		}
		to {
			opacity: 1;
			transform: translateY(0);
		}
	}
</style>
