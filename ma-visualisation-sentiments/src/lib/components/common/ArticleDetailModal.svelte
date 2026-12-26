<!--
  ArticleDetailModal Component
  
  A full-screen modal component for displaying article details with glass morphism styling.
  Uses the FullScreenModal wrapper for consistent full-screen experience.
  
  Usage:
  <ArticleDetailModal 
    article={selectedArticle} 
    open={showModal} 
    onClose={() => showModal = false} 
  />
-->
<script lang="ts">
	import type { Article } from '#lib/types/data.js';
	import { t } from '#lib/i18n/index.js';
	import { fmtDate } from '#lib/i18n/utils.js';
	import ArticleDetail from '#lib/components/data-display/ArticleDetail.svelte';
	import { getJournalName } from '#lib/utils/format.js';
	import FullScreenModal from './FullScreenModal.svelte';
	import NewspaperIcon from '@lucide/svelte/icons/newspaper';

	interface ArticleDetailModalProps {
		/** The article to display */
		article: Article | null;
		/** Whether the modal is open */
		open: boolean;
		/** Callback when the modal should close */
		onClose: () => void;
	}

	let { article, open, onClose }: ArticleDetailModalProps = $props();

	// Derive subtitle from article metadata
	let subtitle = $derived(
		article
			? [
					getJournalName(article),
					article.publication_date ? $fmtDate(article.publication_date) : ''
				]
					.filter(Boolean)
					.join(' • ')
			: ''
	);
</script>

{#if article}
	<FullScreenModal
		{open}
		{onClose}
		title={article['o:title'] ?? $t.article.titleNotAvailable}
		titleLang={article['o:title'] ? 'fr' : undefined}
		{subtitle}
		accentVariant="primary"
	>
		{#snippet headerIcon()}
			<!-- A Lucide `class` is a prop, not a scoped class: the colour lives on
			     a real element and reaches the icon through currentColor. -->
			<span class="header-icon"><NewspaperIcon size={20} /></span>
		{/snippet}

		<ArticleDetail {article} />
	</FullScreenModal>
{/if}

<style>
	.header-icon {
		display: inline-flex;
		color: var(--color-primary-400);
	}
</style>
