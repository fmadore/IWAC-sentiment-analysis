<!--
  JudgeComparison

  The published arbiter and a second judge on the articles both rated: how
  often they agree, each model's polarity against both, whether a judge
  favours its own developer's model, and the articles where they part.

  Own ratings only. The analysis each judge *preferred* is never compared:
  each read a different panel under its own letters, so the same letter names
  two models. All statistics are pure functions in `utils/judgeComparison.ts`,
  held to the Python by a shared fixture.
-->
<script lang="ts">
	import { dec, fmtDate, num, pct } from '#lib/i18n/utils.js';
	import { t } from '#lib/i18n/index.js';
	import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
	import { publishedJudge, secondJudge } from '#lib/stores/index.js';
	import { datasetState } from '#lib/stores/datasets.svelte.js';
	import { paginationURLState } from '#lib/stores/view-options.svelte.js';
	import type { DatasetId } from '#lib/types/data.js';
	import type { ArbiterV2Row } from '#lib/utils/arbiterV2.js';
	import { fillTemplate } from '#lib/utils/fillTemplate.js';
	import {
		BOOTSTRAP_SAMPLES,
		compareJudges,
		judgePairMatches,
		judgeSplits,
		ownDeveloperAffinity,
		polarityAgreement,
		sharedPolaritiesOf,
		type Estimate,
		type JudgeAffinity
	} from '#lib/utils/judgeComparison.js';
	import { createPagination } from '#lib/utils/pagination.svelte.js';
	import type { Proportion } from '#lib/utils/stats.js';
	import { revealTable } from '#lib/utils/tableScroll.js';
	import { isCompact } from '#lib/utils/viewport.svelte.js';
	import ChartCard from '#lib/components/ui/ChartCard.svelte';
	import ArticleCard from '#lib/components/common/ArticleCard.svelte';
	import EmptyState from '#lib/components/common/EmptyState.svelte';
	import PaginationControls from '#lib/components/common/PaginationControls.svelte';
	import RowDetailButton from '#lib/components/common/RowDetailButton.svelte';
	import SentimentBadge from '#lib/components/common/SentimentBadge.svelte';
	import ShareSwatch from '#lib/components/common/ShareSwatch.svelte';

	let { onSelect }: { onSelect: (articleId: string) => void } = $props();

	const names = $derived([
		publishedJudge.name ?? $t.arbiterV2.modelName,
		secondJudge.name ?? $t.judges.second
	]);
	const judges = [publishedJudge, secondJudge] as const;

	const comparison = $derived(compareJudges(publishedJudge.data, secondJudge.data));
	const shared = $derived(
		sharedPolaritiesOf(publishedJudge.rows, secondJudge.rows, datasetIdsOf('v2'))
	);
	const secondOnly = $derived(secondJudge.rows.length - comparison.sharedArticles);

	const agreement = $derived(shared && polarityAgreement(shared));
	const matches = $derived(shared ? judgePairMatches(shared) : []);
	const affinity = $derived(
		shared && ownDeveloperAffinity(shared, [publishedJudge.developer, secondJudge.developer])
	);
	const splits = $derived(judgeSplits(publishedJudge.rows, secondJudge.rows));

	const pagination = createPagination({
		state: paginationURLState('panel'),
		totalItems: () => splits.length,
		initialItemsPerPage: 25,
		itemsPerPageOptions: [10, 25, 50, 100],
		maxVisiblePages: () => (isCompact() ? 3 : 5),
		onPageChange: () => revealTable(splitHead)
	});
	const page = $derived(splits.slice(pagination.startIndex, pagination.endIndex));
	let splitHead = $state<HTMLElement>();

	const nameOf = (id: DatasetId) => datasetState.getById(id)?.name ?? id;

	const titleOf = (row: ArbiterV2Row) => row.title || `#${row.articleId}`;
	const metaOf = (row: ArbiterV2Row) =>
		[row.journal, row.date ? $fmtDate(row.date) : ''].filter(Boolean).join(' • ');
	const detailLabel = (row: ArbiterV2Row) => `${$t.arbiterV2.viewArticleDetails}: ${titleOf(row)}`;

	const interval = (value: Proportion) => `${$pct(value.low, 1)}–${$pct(value.high, 1)}`;

	/** A difference of shares, in signed percentage points. */
	function points(value: number): string {
		const rounded = $dec(Math.abs(value) * 100, 1);
		if (Number(Math.abs(value * 100).toFixed(1)) === 0) return rounded;
		return `${value > 0 ? '+' : '−'}${rounded}`;
	}

	function withInterval(estimate: Estimate): string {
		if (estimate.value === null || estimate.low === null || estimate.high === null)
			return $t.judges.undefinedEstimate;
		return fillTemplate($t.judges.estimate, {
			value: $dec(estimate.value, 2),
			low: $dec(estimate.low, 2),
			high: $dec(estimate.high, 2)
		});
	}

	function readingText(reading: JudgeAffinity['reading']): string {
		if (reading === 'above') return $t.judges.readingAbove;
		return reading === 'below' ? $t.judges.readingBelow : $t.judges.readingUnclear;
	}
</script>

{#snippet difference(estimate: Estimate)}
	{#if estimate.value === null}
		—
	{:else}
		{points(estimate.value)}
		{#if estimate.low !== null && estimate.high !== null}
			<span class="detail">
				{$t.arbiterV2.interval}
				{points(estimate.low)} … {points(estimate.high)}
			</span>
		{/if}
	{/if}
{/snippet}

{#snippet judgeRate(rate: Proportion, withheld: boolean)}
	{#if rate.n === 0}
		—
	{:else}
		<strong>{$pct(rate.share ?? 0, 1)}</strong>
		<span class="detail">{interval(rate)} · n {$num(rate.n)}</span>
	{/if}
	{#if withheld}<span class="detail">{$t.arbiterV2.recusedRow}</span>{/if}
{/snippet}

{#if comparison.sharedArticles === 0}
	<EmptyState title={$t.judges.compareTitle} lede={$t.judges.noneShared} />
{:else}
	<p class="scope">
		{fillTemplate($t.judges.scope, {
			first: names[0],
			second: names[1],
			shared: $num(comparison.sharedArticles)
		})}
		{#if secondOnly > 0}
			{fillTemplate($t.judges.scopeOnly, { second: names[1], only: $num(secondOnly) })}
		{/if}
	</p>

	<div class="cards">
		<ChartCard variant="arbiter">
			<h2 class="title">{$t.judges.agreementTitle}</h2>
			<div class="scroll-shadow-x">
				<table class="judge-table">
					<caption class="sr-only">{$t.judges.agreementTitle}</caption>
					<thead>
						<tr>
							<th scope="col">{$t.judges.dimension}</th>
							<th scope="col">{$t.judges.articles}</th>
							<th scope="col">{$t.arbiterV2.exactMatch}</th>
							<th scope="col">{$t.arbiterV2.withinOne}</th>
							<th scope="col">{$t.judges.kappa}</th>
						</tr>
					</thead>
					<tbody>
						{#each comparison.dimensions as row (row.dimension)}
							<tr>
								<th scope="row">{$t.arbiterV2[row.dimension]}</th>
								<td>{$num(row.shared)}</td>
								<td>
									{#if row.exact.n > 0}
										<strong>{$pct(row.exact.share ?? 0, 1)}</strong>
										<span class="detail">{$t.arbiterV2.interval} {interval(row.exact)}</span>
									{:else}—{/if}
								</td>
								<td>
									{#if row.withinOne.n > 0}
										{$pct(row.withinOne.share ?? 0, 1)}
										{#if row.withinOne.n !== row.shared}
											<span class="detail">n {$num(row.withinOne.n)}</span>
										{/if}
									{:else}—{/if}
								</td>
								<td>{row.kappa === null ? '—' : $dec(row.kappa, 2)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if agreement && agreement.sameSide.n > 0}
				<p class="note">
					{fillTemplate($t.judges.polarityNote, {
						share: $pct(agreement.sameSide.share ?? 0, 1),
						n: $num(agreement.sameSide.n),
						low: $pct(agreement.sameSide.low, 1),
						high: $pct(agreement.sameSide.high, 1),
						kappa: withInterval(agreement.kappa),
						weighted: withInterval(agreement.weightedKappa)
					})}
				</p>
			{/if}
		</ChartCard>

		{#if !shared || !affinity}
			<p class="note">{$t.arbiterV2.panelLoading}</p>
		{:else}
			<ChartCard variant="arbiter">
				<h2 class="title">{$t.judges.matchTitle}</h2>
				<p class="note lede">{$t.judges.matchNote}</p>
				<!-- Which mark is which judge; the table heads repeat the names. -->
				<p class="key" aria-hidden="true">
					{#each names as name, index (index)}
						<span class="key-item"><span class="mark" data-judge={index}></span>{name}</span>
					{/each}
				</p>
				<div class="scroll-shadow-x">
					<table class="judge-table">
						<caption class="sr-only">{$t.judges.matchTitle}</caption>
						<thead>
							<tr>
								<th scope="col">{$t.arbiterV2.matchModel}</th>
								<td class="track-cell axis" aria-hidden="true">
									<span class="axis-row">
										<span>{$pct(0, 0)}</span><span>{$pct(0.5, 0)}</span><span>{$pct(1, 0)}</span>
									</span>
								</td>
								{#each names as name, index (index)}<th scope="col">{name}</th>{/each}
								<th scope="col">{$t.judges.difference}</th>
							</tr>
						</thead>
						<tbody>
							{#each matches as match (match.modelId)}
								{const shares = $derived(match.rates.map((rate) => rate.share))}
								<tr>
									<th scope="row">
										<span class="model">
											<ShareSwatch color={datasetState.getById(match.modelId)?.color} />
											{nameOf(match.modelId)}
										</span>
									</th>
									<td class="track-cell" aria-hidden="true">
										<span class="track">
											{#if shares[0] !== null && shares[1] !== null}
												<span
													class="span"
													style:left="{Math.min(shares[0], shares[1]) * 100}%"
													style:width="{Math.abs(shares[1] - shares[0]) * 100}%"
												></span>
											{/if}
											{#each shares as share, index (index)}
												{#if share !== null}
													<span class="mark" data-judge={index} style:left="{share * 100}%"></span>
												{/if}
											{/each}
										</span>
									</td>
									{#each match.rates as rate, index (index)}
										<td>
											{@render judgeRate(rate, judges[index].recusedIds.includes(match.modelId))}
										</td>
									{/each}
									<td>{match.gap === null ? '—' : points(match.gap)}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</ChartCard>

			<ChartCard variant="arbiter">
				<h2 class="title">{$t.judges.affinityTitle}</h2>
				<p class="note lede">
					{fillTemplate($t.judges.affinityLede, {
						controls: affinity.controls.map(nameOf).join(', ')
					})}
				</p>
				<div class="scroll-shadow-x">
					<table class="judge-table">
						<caption class="sr-only">{$t.judges.affinityTitle}</caption>
						<thead>
							<tr>
								<th scope="col">{$t.judges.affinityJudge}</th>
								<th scope="col">{$t.judges.affinityOwn}</th>
								<th scope="col">{$t.judges.affinityOwnGap}</th>
								<th scope="col">{$t.judges.affinityControlGap}</th>
								<th scope="col">{$t.judges.affinityLeft}</th>
							</tr>
						</thead>
						<tbody>
							{#each affinity.judges as judge, index (index)}
								<tr>
									<th scope="row">{names[index]}</th>
									<td>{judge.ownModels.map(nameOf).join(', ')}</td>
									<td>{@render difference(judge.ownGap)}</td>
									<td>{@render difference(judge.controlGap)}</td>
									<td><strong>{@render difference(judge.difference)}</strong></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				<ul class="readings">
					{#each affinity.judges as judge, index (index)}
						<li><strong>{names[index]}</strong> · {readingText(judge.reading)}</li>
					{/each}
				</ul>
				<p class="note">{$t.judges.affinityCaveat}</p>
				<p class="note">
					{fillTemplate($t.judges.bootstrapNote, {
						articles: $num(affinity.articles),
						samples: $num(BOOTSTRAP_SAMPLES)
					})}
				</p>
			</ChartCard>
		{/if}

		<ChartCard variant="arbiter">
			<h2 class="title table-anchor" bind:this={splitHead}>{$t.judges.splitTitle}</h2>
			{#if splits.length === 0}
				<p class="note lede">{$t.judges.splitNone}</p>
			{:else}
				<p class="note lede">
					{fillTemplate($t.judges.splitLede, {
						count: $num(splits.length),
						opposite: $num(splits.filter((split) => split.opposite).length)
					})}
				</p>
				{#if isCompact()}
					<!-- A phone has no room for both ratings beside a title. -->
					<ul class="cards-list">
						{#each page as split (split.first.articleId)}
							<ArticleCard
								title={titleOf(split.first)}
								label={detailLabel(split.first)}
								meta={metaOf(split.first)}
								onselect={() => onSelect(split.first.articleId)}
								accent="arbiter"
							>
								<span class="card-ratings">
									{#each [split.first, split.second] as row, index (index)}
										<span class="card-rating">
											{names[index]}
											<SentimentBadge
												type="polarity"
												value={row.evaluation.arbiter.polarity.score}
												size="sm"
											/>
										</span>
									{/each}
									{#if split.opposite}<span class="card-gap">{$t.judges.opposite}</span>{/if}
								</span>
							</ArticleCard>
						{/each}
					</ul>
				{:else}
					<div class="scroll-shadow-x">
						<table class="judge-table">
							<caption class="sr-only">{$t.judges.splitTitle}</caption>
							<thead>
								<tr>
									<th scope="col">{$t.table.articleTitle}</th>
									{#each names as name, index (index)}<th scope="col">{name}</th>{/each}
									<th scope="col">{$t.judges.gap}</th>
								</tr>
							</thead>
							<tbody>
								{#each page as split (split.first.articleId)}
									{const title = $derived(titleOf(split.first))}
									<!-- Mouse convenience; the title button is the accessible control. -->
									<tr class="split-row" onclick={() => onSelect(split.first.articleId)}>
										<th scope="row" class="split-title">
											<RowDetailButton
												label={detailLabel(split.first)}
												onclick={() => onSelect(split.first.articleId)}
												clamp
											>
												{title}
											</RowDetailButton>
											<span class="detail">
												{metaOf(split.first)}
											</span>
										</th>
										{#each [split.first, split.second] as row, index (index)}
											<td>
												<SentimentBadge
													type="polarity"
													value={row.evaluation.arbiter.polarity.score}
													size="sm"
												/>
											</td>
										{/each}
										<td>
											{split.gap === null ? '—' : $num(split.gap)}
											{#if split.opposite}
												<span class="detail">{$t.judges.opposite}</span>
											{/if}
										</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				{/if}
				{#if pagination.totalPages > 1}
					<div class="pages"><PaginationControls {pagination} showLabels={!isCompact()} /></div>
				{/if}
			{/if}
		</ChartCard>
	</div>
{/if}

<style>
	.scope {
		margin: 0 0 var(--space-6);
		font-size: var(--font-size-base);
		line-height: var(--line-height-relaxed);
		color: var(--text-secondary);
		max-width: var(--prose-width);
	}

	.cards {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: var(--space-6);
	}

	.title {
		font-family: var(--font-display);
		font-size: var(--font-size-lg);
		font-weight: var(--font-weight-semibold);
		color: var(--text-primary);
		margin: 0 0 var(--space-3);
	}

	.note {
		margin: var(--space-3) 0 0;
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-muted);
		max-width: var(--prose-width);
	}

	.note.lede {
		margin: 0 0 var(--space-3);
	}

	.model {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
	}

	/* A dot plot on 0–100%, the two judges told apart by shape as well as hue.
	   The figures beside it carry the values, so it is hidden from assistive
	   technology and dropped where the table has no room for it. */
	.track-cell {
		display: none;
	}

	.track {
		position: relative;
		display: block;
		height: var(--space-5);
		background: linear-gradient(var(--border-default), var(--border-default)) center / 100% 1px
			no-repeat;
	}

	.span {
		position: absolute;
		top: calc(50% - 1px);
		height: 2px;
		background: var(--text-muted);
	}

	.mark {
		display: inline-block;
		width: var(--space-3);
		height: var(--space-3);
		border: 2px solid var(--sentiment-arbiter);
		border-radius: 50%;
		background: var(--sentiment-arbiter);
	}

	.mark[data-judge='1'] {
		border-color: var(--text-primary);
		border-radius: 0;
		background: var(--surface-card);
		rotate: 45deg;
		scale: 0.8;
	}

	.track .mark {
		position: absolute;
		top: 50%;
		translate: -50% -50%;
	}

	.axis-row {
		display: flex;
		justify-content: space-between;
		font-family: var(--font-mono);
		font-size: var(--font-size-eyebrow);
		color: var(--text-muted);
	}

	.axis {
		vertical-align: bottom;
		background: var(--surface-card-elevated);
	}

	.key {
		display: none;
		flex-wrap: wrap;
		gap: var(--space-4);
		margin: 0 0 var(--space-3);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
	}

	.key-item {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
	}

	@media (min-width: 1024px) {
		.track-cell {
			display: table-cell;
			width: 34%;
			vertical-align: middle;
		}

		.key {
			display: flex;
		}
	}

	.readings {
		margin: var(--space-3) 0 0;
		padding: 0;
		list-style: none;
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-primary);
	}

	.split-title {
		min-width: 12rem;
	}

	.split-row {
		cursor: pointer;
	}

	.split-row:hover {
		background: var(--surface-hover);
	}

	.cards-list {
		display: grid;
		gap: var(--space-3);
		margin: 0;
		padding: 0;
		list-style: none;
	}

	.card-ratings {
		display: grid;
		gap: var(--space-2);
		font-size: var(--font-size-sm);
		color: var(--text-secondary);
	}

	.card-rating {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
	}

	.card-gap {
		font-size: var(--font-size-xs);
		color: var(--text-muted);
	}

	.pages {
		margin-top: var(--space-4);
	}
</style>
