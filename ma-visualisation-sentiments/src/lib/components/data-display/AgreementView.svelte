<!--
  AgreementView Component

  Answers the question the comparison view structurally cannot: not "how far
  apart are these two models on this article?" but "what is the relationship
  between these two models?"

  The comparison view's scalar discrepancy score cannot separate a systematic
  recalibration from genuine disagreement. On this corpus that distinction is
  the headline: ChatGPT and Mistral agree on centrality only 40% of the time,
  yet nearly all their disagreement is Mistral labelling exactly one notch
  lower — kappa 0.25, weighted kappa 0.73. A mean discrepancy of 1.48 points
  describes that as noise. The matrix and the two kappas describe it correctly.

  The view answers at two scopes, and the toggle is explicit rather than implied.
  It used to be pair-framed throughout — a ModelPairPicker in the header, every
  panel below it pair-scoped — and the panel-wide section that has since grown
  underneath would have left that picker visually governing charts it has no
  effect on. So the picker renders only in pair scope.
-->
<script lang="ts">
	import { datasetReadiness } from '#lib/utils/datasetReadiness.js';
	import { getPairModels } from '#lib/domain/sentimentContract.js';
	import DatasetLoadError from '../common/DatasetLoadError.svelte';
	import { analysisState } from '#lib/stores/analysis.svelte.js';
	import { datasetState, articleState } from '#lib/stores/index.js';
	import { dec, num, pct } from '#lib/i18n/utils.js';
	import {
		pairAgreement,
		modelMarginals,
		AGREEMENT_DIMENSIONS,
		DIMENSION_CATEGORIES,
		type AgreementDimension
	} from '#lib/stores/index.js';
	import { getPairModelNames } from '#lib/types/data.js';
	import { datasetIdsOf } from '#lib/domain/sentimentContract.js';
	import { t } from '#lib/i18n/index.js';
	import StatCard from '#lib/components/common/StatCard.svelte';
	import StatCardGrid from '#lib/components/common/StatCardGrid.svelte';
	import ModelPairPicker from '#lib/components/ui/ModelPairPicker.svelte';
	import CountryFilter from '#lib/components/filters/CountryFilter.svelte';
	import JournalFilter from '#lib/components/filters/JournalFilter.svelte';
	import AgreementMatrix from '#lib/components/viz/AgreementMatrix.svelte';
	import ModelCalibrationChart from '#lib/components/viz/ModelCalibrationChart.svelte';
	import ChartTypeToggle from '#lib/components/viz/ChartTypeToggle.svelte';
	import ConsensusSection from './ConsensusSection.svelte';
	import PanelReliabilitySection from './PanelReliabilitySection.svelte';
	import ModelAgreementOverview from '../viz/ModelAgreementOverview.svelte';
	import ChartCard from '#lib/components/ui/ChartCard.svelte';
	import SectionJumps from '#lib/components/common/SectionJumps.svelte';
	import LoadingState from '#lib/components/common/LoadingState.svelte';
	import TargetIcon from '@lucide/svelte/icons/target';
	import ScaleIcon from '@lucide/svelte/icons/scale';
	import LayersIcon from '@lucide/svelte/icons/layers';
	import GitCompareIcon from '@lucide/svelte/icons/git-compare';
	import NetworkIcon from '@lucide/svelte/icons/network';

	// 'panel', not 'trio': the current generation has six models, and a value
	// named for three would be the same class of lie as a class name that stopped
	// meaning what it looks like.

	const scopeOptions = $derived([
		{ value: 'pair', label: $t.agreement.scopePair, icon: GitCompareIcon },
		{ value: 'panel', label: $t.agreement.scopePanel, icon: NetworkIcon }
	]);

	/** The panel scope's sections, in page order; each id is set where the section is drawn. */
	const panelSections = $derived([
		{ id: 'agreement-reliability', label: $t.agreement.jumpReliability },
		{ id: 'agreement-applicability', label: $t.agreement.jumpApplicability },
		{ id: 'agreement-pairs', label: $t.agreement.jumpPairs },
		{ id: 'agreement-calibration', label: $t.agreement.jumpCalibration },
		{ id: 'agreement-consensus', label: $t.agreement.jumpConsensus },
		{ id: 'agreement-direction', label: $t.agreement.jumpDirection },
		{ id: 'agreement-newspapers', label: $t.agreement.jumpNewspapers },
		{ id: 'agreement-dissent', label: $t.agreement.jumpDissent },
		{ id: 'agreement-patterns', label: $t.agreement.jumpPatterns },
		{ id: 'agreement-flow', label: $t.agreement.jumpFlow },
		{ id: 'agreement-scatter', label: $t.agreement.jumpScatter }
	]);

	const agreement = $derived(pairAgreement.current);
	const marginals = $derived(modelMarginals.current);
	const modelNames = $derived(
		getPairModelNames(datasetState.pair, datasetState.availableInGeneration)
	);

	const active = $derived(agreement?.[analysisState.dimension] ?? null);

	const dimensionLabels = $derived<Record<AgreementDimension, string>>({
		polarity: $t.filters.polarity,
		subjectivity: $t.filters.subjectivity,
		centrality: $t.filters.centrality
	});

	const requiredIds = $derived(
		analysisState.scope === 'panel'
			? datasetIdsOf(datasetState.generation)
			: getPairModels(datasetState.pair)
	);
	const loadStatus = $derived(datasetReadiness(requiredIds, articleState.loadStates));
	const ready = $derived(loadStatus.ready && agreement !== null);

	function formatKappa(value: number): string {
		return Number.isNaN(value) ? '—' : $dec(value, 3);
	}

	function formatPercent(value: number): string {
		return Number.isFinite(value) ? $pct(value, 1) : $t.agreementResearch.undefined;
	}

	/*
	 * No verbal strength band under Cohen's kappa: the Landis–Koch labels are
	 * arbitrary cut-points with no grounding for this task, and they read as a
	 * verdict. The card states the n instead.
	 */
	const methodLabel = $derived(
		active?.weightedMethod === 'ordinal-v1'
			? $t.agreementResearch.legacyMethod
			: $t.agreementResearch.ordinalMethod
	);
</script>

{#if loadStatus.failed.length > 0}
	<DatasetLoadError ids={loadStatus.failed} />
{:else if !ready}
	<LoadingState />
{:else if active}
	<!-- Dimension selector -->
	<div class="agreement-controls">
		<div class="dimension-tabs" role="tablist" aria-label={$t.agreement.dimensionSelector}>
			{#each AGREEMENT_DIMENSIONS as dimension (dimension)}
				<button
					role="tab"
					class="dimension-tab"
					data-active={analysisState.dimension === dimension}
					aria-selected={analysisState.dimension === dimension}
					tabindex={analysisState.dimension === dimension ? 0 : -1}
					onkeydown={(event) => {
						const i = AGREEMENT_DIMENSIONS.indexOf(dimension);
						const next =
							event.key === 'ArrowRight'
								? (i + 1) % 3
								: event.key === 'ArrowLeft'
									? (i + 2) % 3
									: event.key === 'Home'
										? 0
										: event.key === 'End'
											? 2
											: null;
						if (next !== null) {
							event.preventDefault();
							analysisState.dimension = AGREEMENT_DIMENSIONS[next];
							(event.currentTarget.parentElement?.children[next] as HTMLElement)?.focus();
						}
					}}
					onclick={() => (analysisState.dimension = dimension)}
				>
					{dimensionLabels[dimension]}
				</button>
			{/each}
		</div>

		<div class="scope-controls">
			<ChartTypeToggle
				options={scopeOptions}
				value={analysisState.scope}
				onChange={(value) => (analysisState.scope = value as 'pair' | 'panel')}
				ariaLabel={$t.agreement.scopeLabel}
			/>
			<!--
				Only in pair scope: a picker sitting above charts it cannot affect
				reads as a control that is broken.
			-->
			{#if analysisState.scope === 'pair'}
				<ModelPairPicker />
			{/if}
		</div>
	</div>

	<!--
		Corpus-scope facets only. Polarity/subjectivity/centrality filters are
		deliberately absent: selecting articles BY the label under comparison
		would make every agreement statistic below circular.
	-->
	<div class="agreement-facets mb-6">
		<CountryFilter />
		<JournalFilter />
	</div>

	{#if analysisState.scope === 'pair'}
		<h2 id="agreement-pair-detail" class="sr-only" tabindex="-1">
			{$t.agreement.matrixTitle}: {modelNames.modelAName} / {modelNames.modelBName}
		</h2>
		<!-- Headline statistics for the active dimension -->
		<StatCardGrid>
			<StatCard
				label={$t.agreement.exactAgreement}
				value={formatPercent(active.matrix.n > 0 ? active.matrix.exactAgreement : NaN)}
				detail="{$num(active.matrix.n)} {$t.agreement.articlesCompared}"
				tooltip={$t.agreement.exactAgreementHelp}
				accent="comparison"
			>
				{#snippet icon()}<TargetIcon size={20} />{/snippet}
			</StatCard>

			<StatCard
				label={$t.agreement.adjacentAgreement}
				value={formatPercent(active.ordinalAdjacency.value)}
				detail={$t.reliability.chanceWithinOne
					.replace('{value}', formatPercent(active.ordinalAdjacency.expected))
					.replace('{count}', $num(active.ordinalAdjacency.n))}
				tooltip={$t.reliability.chanceWithinOneHelp}
				accent="comparison"
			>
				{#snippet icon()}<LayersIcon size={20} />{/snippet}
			</StatCard>

			<StatCard
				label={$t.agreement.kappa}
				value={formatKappa(active.kappa.kappa)}
				detail="{$num(active.kappa.n)} {$t.agreement.articlesCompared}"
				tooltip={$t.agreement.kappaHelp}
				accent="arbiter"
				preserveLabelCase
			>
				{#snippet icon()}<ScaleIcon size={20} />{/snippet}
			</StatCard>

			<StatCard
				label={$t.agreement.weightedKappa}
				value={formatKappa(active.weightedKappa.kappa)}
				detail={$t.agreementResearch.weightedN
					.replace('{count}', $num(active.weightedKappa.n))
					.replace('{method}', methodLabel)}
				tooltip={$t.agreementResearch.closeAgreementNote}
				accent="arbiter"
				preserveLabelCase
			>
				{#snippet icon()}<ScaleIcon size={20} />{/snippet}
			</StatCard>
		</StatCardGrid>

		<p class="reading-note">
			{analysisState.dimension === 'polarity'
				? datasetState.generation === 'v1'
					? $t.agreementResearch.weightedLegacyNote
					: $t.agreementResearch.weightedApplicableNote
				: $t.agreementResearch.weightedAllNote}
		</p>

		<ChartCard variant="comparison">
			<AgreementMatrix
				matrix={active.matrix}
				dimension={analysisState.dimension}
				modelAName={modelNames.modelAName}
				modelBName={modelNames.modelBName}
			/>
		</ChartCard>
	{:else}
		<!--
			Panel scope. The Fleiss cards and the calibration chart already read the
			whole generation, so they move here rather than being rebuilt — this is
			where they always belonged.
		-->
		<SectionJumps label={$t.agreement.jumpLabel} sections={panelSections} />

		<PanelReliabilitySection dimension={analysisState.dimension} {dimensionLabels} />

		<ChartCard id="agreement-pairs" variant="comparison" class="mb-6">
			<ModelAgreementOverview dimension={analysisState.dimension} />
		</ChartCard>

		{#if marginals}
			<ChartCard id="agreement-calibration" variant="comparison" class="mb-6">
				<ModelCalibrationChart
					marginals={marginals[analysisState.dimension]}
					dimension={analysisState.dimension}
					categories={DIMENSION_CATEGORIES[analysisState.dimension]}
				/>
			</ChartCard>
		{/if}

		<ConsensusSection dimension={analysisState.dimension} />
	{/if}
{/if}

<style>
	/* Every control in this row is one height (--size-control-lg, the pair
	   picker's selects) and the row aligns to the bottom edge, so the tabs and
	   the scope toggle line up with the selects rather than floating against
	   the eyebrow labels above them. */
	.agreement-controls {
		display: flex;
		flex-wrap: wrap;
		align-items: flex-end;
		gap: var(--space-2);
		margin-bottom: var(--space-5);
		padding-bottom: var(--space-4);
		border-bottom: 1px solid var(--border-subtle);
	}
	.dimension-tabs {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-2);
	}

	.dimension-tab {
		display: inline-flex;
		align-items: center;
		min-height: var(--size-control-lg);
		border-radius: var(--radius-panel);
		font-family: var(--font-mono);
		font-size: var(--font-size-xs);
		font-weight: 500;
		letter-spacing: var(--tracking-wide);
		text-transform: uppercase;
		padding: var(--space-2) var(--space-4);
		color: var(--text-muted);
		background: transparent;
		border: 1px solid var(--border-subtle);
		cursor: pointer;
		transition:
			background-color var(--timing-fast) var(--easing-default),
			border-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.dimension-tab:hover:not([data-active='true']) {
		color: var(--text-primary);
		background: var(--surface-hover);
	}

	.dimension-tab[data-active='true'] {
		color: var(--accent);
		background: var(--accent-soft);
		border-color: color-mix(in oklab, var(--accent) 40%, transparent);
	}

	/* Scope toggle and, in pair scope, the picker it governs. */
	.scope-controls {
		display: flex;
		flex-wrap: wrap;
		align-items: flex-end;
		gap: var(--space-3);
		margin-left: 0;
		width: 100%;
	}

	/* The toggle is shared; only here does it need to match the selects. */
	.scope-controls :global(.chart-type-toggle) {
		min-height: var(--size-control-lg);
	}

	@media (min-width: 640px) {
		.scope-controls {
			margin-left: auto;
			width: auto;
		}
	}

	.agreement-facets {
		display: grid;
		grid-template-columns: 1fr;
		gap: var(--space-4);
	}

	@media (min-width: 1024px) {
		.agreement-facets {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}

	/* Plain-language reading of the two kappas when they diverge sharply. */
	.reading-note {
		font-family: var(--font-sans);
		font-size: var(--font-size-sm);
		line-height: var(--line-height-relaxed);
		color: var(--text-secondary);
		max-width: var(--prose-width);
		padding: var(--space-3) var(--space-4);
		margin-bottom: var(--space-5);
		background: var(--surface-subtle);
		border-left: 2px solid var(--accent);
	}
</style>
