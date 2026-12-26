<!--
  SentimentMap Component

  Where the corpus talks about, and how it talks about it. One bubble per
  geocoded place: radius = how many of the currently filtered articles mention
  it, fill = their mean polarity.

  WORLD EXTENT, NOT WEST AFRICA. A quarter of the article-place pairs sit
  outside the region — La Mecque, Djeddah, Médine, Arabie saoudite, plus France
  and the Maghreb. That pilgrimage-and-diaspora axis is arguably the most
  interesting thing here, and a regional viewport would silently drop it.

  THE `svelte-maplibre-gl/vite` IMPORT IS LOAD-BEARING. MapLibre GL JS v6 is
  ESM-only and no longer bundles its own worker: it resolves one from
  `import.meta.url`, which no bundler's module graph can answer, so
  `setWorkerUrl()` must run before any map is constructed. That side-effect
  module is the Vite answer — it hands MapLibre the URL of a worker chunk built
  through Vite's own worker pipeline (`?worker&url`, NOT `?url`: the dist worker
  imports a sibling `maplibre-gl-shared.mjs`, and `?url` would emit it verbatim
  without that sibling, so it dies on its first import in production only).
  Drop the import and the failure is silent in the worst way: the map
  constructs, registers its sources and layers, raises no error — and paints
  nothing, because no GeoJSON source ever finishes parsing.

  It lives HERE, not in the root layout, because this component is itself the
  lazy chunk (see `ViewContent.svelte`) — registering the worker at app entry
  would drag the map's dependency into every other view's critical path.

  NO TILE SERVER. MapLibre is pointed at a bundled Natural Earth GeoJSON rather
  than a hosted basemap: the app is a static PWA with no third-party runtime
  dependency, and country outlines are all 539 points need to be readable.
  `autoloadGlobalCss={false}` matters for the same reason — the wrapper
  otherwise pulls maplibre-gl.css off a CDN.

  COLOURS ARE HEX. MapLibre's colour parser, like ECharts' zrender, does not
  understand `oklch()` or `color-mix()`; both fall back to black. Everything
  chart-facing comes from `chartTheme.ts`, which holds the sRGB translations.
-->
<script lang="ts">
	import DetailLinkNotice from '#lib/components/common/DetailLinkNotice.svelte';
	import { viewOptionsState } from '#lib/stores/view-options.svelte.js';
	import { onMount } from 'svelte';
	import { mentionCount, dec, num } from '#lib/i18n/utils.js';
	import { LOW_N_THRESHOLD } from '#lib/utils/stats.js';
	// Side effect only, and first on purpose: calls `setWorkerUrl()` with a
	// Vite-built worker chunk. See the header comment — without it v6 renders a
	// blank canvas and reports nothing.
	import 'svelte-maplibre-gl/vite';
	import {
		MapLibre,
		GeoJSONSource,
		CircleLayer,
		FillLayer,
		LineLayer,
		BackgroundLayer,
		NavigationControl,
		Popup
	} from 'svelte-maplibre-gl';
	import 'maplibre-gl/dist/maplibre-gl.css';
	import type { LngLatLike, MapLayerMouseEvent, MapMouseEvent } from 'maplibre-gl';
	import type { FeatureCollection } from 'geojson';
	import { articleState, datasetState } from '#lib/stores/index.js';
	import { placeState, loadPlaces, retryPlaces } from '#lib/stores/places.svelte.js';
	import type { MapDimension } from '#lib/utils/placeAggregation.js';
	import { MAP_DIMENSIONS } from '#lib/utils/placeAggregation.js';
	import {
		circleColorExpression,
		circleRadiusExpression,
		UNSCORED_MEAN
	} from '#lib/utils/mapScales.js';
	import { t } from '#lib/i18n/index.js';
	import LoadingState from '#lib/components/common/LoadingState.svelte';
	import EmptyState from '#lib/components/common/EmptyState.svelte';
	import ResourceLoadError from '#lib/components/common/ResourceLoadError.svelte';
	import ChartDataTable from '#lib/components/common/ChartDataTable.svelte';
	import MapLegend, { BUBBLE_OPACITY, BUBBLE_OPACITY_LOW_N } from './MapLegend.svelte';

	const PLACE_SOURCE = 'iwac-places';
	const PLACE_LAYER = 'iwac-place-bubbles';
	const WORLD_SOURCE = 'iwac-world';

	/** The whole inhabited world, minus the polar caps nothing is tagged in. */
	const WORLD_BOUNDS: [[number, number], [number, number]] = [
		[-130, -35],
		[150, 70]
	];

	const world = $derived(placeState.world);
	let map = $state<import('maplibre-gl').Map>();
	let mapReady = $state(false);
	let restoringCamera = false;
	/**
	 * The `mapCamera` value the map already shows: written by `saveCamera` and
	 * by the restore effect, never rendered (plain, so the effect does not depend
	 * on it). It lets the effect tell its own write's echo — which would jump to
	 * the rounded coordinates after every move — from an external change such as
	 * a shared link or Back/Forward, which it must still apply. `null` means
	 * nothing is applied yet, so a freshly loaded map always restores.
	 */
	let appliedCamera: string | null = null;
	function saveCamera() {
		if (!map || !mapReady || restoringCamera) return;
		const center = map.getCenter();
		const lng = ((((center.lng + 180) % 360) + 360) % 360) - 180;
		const camera = [lng.toFixed(5), center.lat.toFixed(5), map.getZoom().toFixed(3)].join(',');
		appliedCamera = camera;
		viewOptionsState.mapCamera = camera;
	}
	$effect(() => {
		const camera = viewOptionsState.mapCamera;
		if (!map || !mapReady || camera === appliedCamera) return;
		appliedCamera = camera;
		restoringCamera = true;
		try {
			if (camera) {
				const [lng, lat, zoom] = camera.split(',').map(Number);
				map.jumpTo({ center: [lng, lat], zoom });
			} else {
				map.fitBounds(WORLD_BOUNDS, { duration: 0 });
			}
		} finally {
			restoringCamera = false;
		}
	});
	/**
	 * The map unmounts when the selection empties. The next instance is bound
	 * before its `load`, so the restore effect must wait for that `onload` again,
	 * and must restore the camera into it rather than treat it as applied.
	 */
	function resetMapOnUnmount() {
		return () => {
			mapReady = false;
			appliedCamera = null;
		};
	}

	/** Which dimension the bubble fill encodes. Size always means article count. */

	const dimensionLabels = $derived<Record<MapDimension, string>>({
		polarity: $t.filters.polarity,
		subjectivity: $t.filters.subjectivity,
		centrality: $t.filters.centrality
	});

	// Loaded here rather than by the page's orchestration so the places store
	// stays in the map's lazy chunk (see ViewContent.svelte).
	onMount(() => {
		loadPlaces();
	});

	/**
	 * Switching model loads that model's payload if it isn't cached yet. Until
	 * it lands `articleState.filtered` is empty, which is indistinguishable from
	 * "no place matches your filters" — so gate on the dataset actually being
	 * present and show the spinner instead of flashing a wrong empty state.
	 */
	const modelReady = $derived((articleState.datasets[datasetState.selected]?.length ?? 0) > 0);

	const aggregates = $derived(placeState.aggregates);
	const selected = $derived(
		aggregates.find((place) => place.id === viewOptionsState.placeId) ?? null
	);

	/** Largest bubble in the current selection — the radius ramp is relative. */
	const maxCount = $derived(aggregates.length > 0 ? aggregates[0].count : 1);

	const points = $derived<FeatureCollection>({
		type: 'FeatureCollection',
		features: aggregates.map((place) => ({
			type: 'Feature' as const,
			id: place.id,
			geometry: { type: 'Point' as const, coordinates: [place.lng, place.lat] },
			properties: {
				id: place.id,
				title: place.title,
				count: place.count,
				// Only the ACTIVE dimension's mean is published, under a fixed
				// property name, so the paint expression never has to branch on
				// which dimension is showing. MapLibre expressions cannot branch on
				// null, so unscored places get the sentinel `circleColorExpression`
				// tests for explicitly.
				mean: place.stats[viewOptionsState.mapDimension].mean ?? UNSCORED_MEAN,
				// How many articles the mean rests on, for the low-n fade below.
				scored: place.stats[viewOptionsState.mapDimension].scored
			}
		}))
	});

	// Both scales come from `utils/mapScales.ts`, which also feeds MapLegend —
	// see that module for why they are not written inline here.
	const radiusExpression = $derived(circleRadiusExpression(maxCount));
	const colorExpression = $derived(circleColorExpression(viewOptionsState.mapDimension));

	/**
	 * Hover identification. Click opens the full popup (and is citable); a
	 * hover readout names the bubble under the pointer without committing to
	 * it. The map style carries no glyphs endpoint (the app ships no glyph
	 * server and loads nothing third-party), so MapLibre cannot draw text
	 * labels; this HTML overlay is the label instead.
	 */
	let hovered = $state<{ title: string; count: number; x: number; y: number } | null>(null);

	function onPlaceHover(event: MapLayerMouseEvent) {
		const feature = event.features?.[0];
		if (!feature) return;
		event.target.getCanvas().style.cursor = 'pointer';
		hovered = {
			title: String(feature.properties?.title ?? ''),
			count: Number(feature.properties?.count ?? 0),
			x: event.point.x,
			y: event.point.y
		};
	}

	function onPlaceLeave(event: MapLayerMouseEvent) {
		event.target.getCanvas().style.cursor = '';
		hovered = null;
	}

	// Dimension tabs: roving tabindex with arrow keys, Home and End, the
	// same keyboard contract as the agreement view's tabs.
	let tabButtons = $state<HTMLButtonElement[]>([]);
	function onTabKeydown(event: KeyboardEvent, index: number) {
		const last = MAP_DIMENSIONS.length - 1;
		let next = -1;
		if (event.key === 'ArrowRight' || event.key === 'ArrowDown')
			next = index === last ? 0 : index + 1;
		else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp')
			next = index === 0 ? last : index - 1;
		else if (event.key === 'Home') next = 0;
		else if (event.key === 'End') next = last;
		if (next === -1) return;
		event.preventDefault();
		viewOptionsState.mapDimension = MAP_DIMENSIONS[next];
		tabButtons[next]?.focus();
	}

	/**
	 * One handler on the map decides both outcomes of a click: a bubble selects
	 * its place, the background clears the selection. The popup's own
	 * `closeOnClick` is off, because it fired on the same click that chose the
	 * next bubble and won, so moving from one place to another took two clicks.
	 */
	function onMapClick(event: MapMouseEvent) {
		const [feature] = event.target.queryRenderedFeatures(event.point, { layers: [PLACE_LAYER] });
		viewOptionsState.placeId = Number(feature?.properties?.id ?? 0);
	}

	const popupPosition = $derived<LngLatLike | undefined>(
		selected ? [selected.lng, selected.lat] : undefined
	);

	/** Stats for the active dimension of the place in the popup. */
	const selectedStat = $derived(selected ? selected.stats[viewOptionsState.mapDimension] : null);

	/**
	 * Means are aggregated on ranks 1-5 for every dimension; polarity is shown
	 * on the −2..+2 scale the Newspapers view uses, so one place's figure can be
	 * read against one newspaper's — in both the popup and the data table below.
	 */
	function displayMean(mean: number | null): number | null {
		if (mean === null) return null;
		return viewOptionsState.mapDimension === 'polarity' ? mean - 3 : mean;
	}

	function formatMean(mean: number | null): string {
		const shown = displayMean(mean);
		if (shown === null) return '—';
		if (viewOptionsState.mapDimension !== 'polarity') return $dec(shown, 2);
		return `${shown > 0 ? '+' : ''}${$dec(shown, 2)}`;
	}
</script>

<!--
	The dimension picker sits OUTSIDE the state branches on purpose. A filter
	that empties the map on one dimension can have results on another, so the
	control that recovers from an empty map must not be hidden by it.
-->
<div class="map-shell">
	{#if placeState.loaded && modelReady && viewOptionsState.placeId && !selected}
		<DetailLinkNotice onClose={() => (viewOptionsState.placeId = 0)} />
	{/if}
	<div class="dimension-tabs" role="tablist" aria-label={$t.agreement.dimensionSelector}>
		{#each MAP_DIMENSIONS as option, index (option)}
			<button
				bind:this={tabButtons[index]}
				type="button"
				role="tab"
				id="map-tab-{option}"
				aria-controls="map-panel"
				class="dimension-tab"
				data-active={viewOptionsState.mapDimension === option}
				aria-selected={viewOptionsState.mapDimension === option}
				tabindex={viewOptionsState.mapDimension === option ? 0 : -1}
				onclick={() => (viewOptionsState.mapDimension = option)}
				onkeydown={(event) => onTabKeydown(event, index)}
			>
				{dimensionLabels[option]}
			</button>
		{/each}
	</div>

	{#if placeState.loadState.status === 'error'}
		<ResourceLoadError error={placeState.loadState.error} onRetry={() => retryPlaces(fetch)} />
	{:else if placeState.loadState.status !== 'ready' || !world || !modelReady}
		<LoadingState />
	{:else if aggregates.length === 0}
		<EmptyState title={$t.map.noPlacesTitle} lede={$t.map.noPlacesLede} />
	{:else}
		<div
			id="map-panel"
			class="map-frame"
			role="tabpanel"
			aria-labelledby="map-tab-{viewOptionsState.mapDimension}"
			aria-describedby="map-keyboard-note"
			data-map-ready={mapReady}
			{@attach resetMapOnUnmount}
		>
			<MapLibre
				bind:map
				onload={() => (mapReady = true)}
				onmoveend={saveCamera}
				onclick={onMapClick}
				class="map-canvas"
				autoloadGlobalCss={false}
				attributionControl={false}
				bounds={WORLD_BOUNDS}
				maxZoom={9}
				minZoom={0.6}
				dragRotate={false}
				style={{ version: 8, sources: {}, layers: [] }}
			>
				<NavigationControl position="top-right" showCompass={false} />

				<BackgroundLayer paint={{ 'background-color': '#101720' }} />

				<GeoJSONSource id={WORLD_SOURCE} data={world}>
					<FillLayer paint={{ 'fill-color': '#1B2531' }} />
					<LineLayer paint={{ 'line-color': '#2C3644', 'line-width': 0.5 }} />
				</GeoJSONSource>

				<GeoJSONSource id={PLACE_SOURCE} data={points}>
					<CircleLayer
						id={PLACE_LAYER}
						paint={{
							'circle-radius': radiusExpression,
							'circle-color': colorExpression,
							// A bubble whose mean rests on fewer rated articles than the shared
							// floor is faded: its size (a count) is exact, its colour is not.
							'circle-opacity': [
								'case',
								['<', ['get', 'scored'], LOW_N_THRESHOLD],
								BUBBLE_OPACITY_LOW_N,
								BUBBLE_OPACITY
							],
							'circle-stroke-width': 1,
							'circle-stroke-color': '#0A0D12',
							'circle-stroke-opacity': 0.8
						}}
						onmousemove={onPlaceHover}
						onmouseleave={onPlaceLeave}
					/>
				</GeoJSONSource>

				{#if selected && popupPosition}
					<Popup
						lnglat={popupPosition}
						closeButton
						closeOnClick={false}
						onclose={() => (viewOptionsState.placeId = 0)}
					>
						<div class="place-popup">
							<h3 class="popup-title">{selected.title}</h3>
							<p class="popup-count">
								{$mentionCount(selected.count)}
							</p>
							<dl class="popup-stats">
								<dt>
									{$t.map.meanOf.replace(
										'{dimension}',
										dimensionLabels[viewOptionsState.mapDimension]
									)}
								</dt>
								<dd>{formatMean(selectedStat?.mean ?? null)}</dd>
								<dt>{$t.map.scoredArticles}</dt>
								<dd>{$num(selectedStat?.scored ?? 0)}</dd>
							</dl>
						</div>
					</Popup>
				{/if}
			</MapLibre>
			{#if hovered && !selected}
				<div
					class="hover-readout"
					style:left="{hovered.x}px"
					style:top="{hovered.y}px"
					aria-hidden="true"
				>
					<strong>{hovered.title}</strong>
					<span>{$mentionCount(hovered.count)}</span>
				</div>
			{/if}
		</div>
		<!-- The bubbles have no keyboard path (WebGL features are not focusable);
		     the data table under the map lists every place with the same
		     numbers, and this note says so to everyone, not only to screen
		     readers. -->
		<p id="map-keyboard-note" class="map-caveat">{$t.map.keyboardNote}</p>

		<MapLegend
			{maxCount}
			dimension={viewOptionsState.mapDimension}
			label={dimensionLabels[viewOptionsState.mapDimension]}
		/>

		<p class="map-caveat">{$t.map.ordinalNote.replace('{min}', $num(LOW_N_THRESHOLD))}</p>
		<p class="map-caveat">{$t.map.caveat}</p>
	{/if}
</div>

{#if modelReady}
	<ChartDataTable
		columns={[
			{ label: $t.audit.place },
			{ label: $t.audit.count, format: 'integer' },
			{
				label: $t.map.meanOf.replace('{dimension}', dimensionLabels[viewOptionsState.mapDimension]),
				format: 'decimal'
			},
			{ label: $t.map.scoredArticles, format: 'integer' }
		]}
		rows={aggregates.map((p) => [
			p.title,
			p.count,
			displayMean(p.stats[viewOptionsState.mapDimension].mean),
			p.stats[viewOptionsState.mapDimension].scored
		])}
		caption={$t.nav.map}
		filenamePrefix={`places-${viewOptionsState.mapDimension}`}
	/>
{/if}

<style>
	.map-shell {
		display: flex;
		flex-direction: column;
		gap: var(--space-3);
	}

	/* Same idiom as the agreement view's dimension tabs — same control, same look. */
	.dimension-tabs {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: var(--space-2);
		padding-bottom: var(--space-3);
		border-bottom: 1px solid var(--border-subtle);
	}

	.dimension-tab {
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

	.map-frame {
		position: relative;
	}

	/* Follows the pointer, offset so it never sits under it. */
	.hover-readout {
		position: absolute;
		z-index: var(--z-raised);
		transform: translate(var(--space-3), calc(-100% - var(--space-2)));
		display: flex;
		flex-direction: column;
		gap: var(--space-0-5);
		max-width: 16rem;
		padding: var(--space-1-5) var(--space-2-5);
		pointer-events: none;
		font-size: var(--font-size-xs);
		line-height: var(--line-height-snug);
		color: var(--text-secondary);
		background: var(--surface-card-elevated);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-hairline);
		box-shadow: var(--elevation-sticky);
	}

	.hover-readout strong {
		color: var(--text-primary);
		font-weight: var(--font-weight-semibold);
	}

	.map-shell :global(.map-canvas) {
		width: 100%;
		height: clamp(420px, 62vh, 720px);
		background: var(--surface-card);
		border: 1px solid var(--border-subtle);
	}

	.map-caveat {
		font-family: var(--font-sans);
		font-size: var(--font-size-xs);
		line-height: var(--line-height-relaxed);
		color: var(--text-muted);
		max-width: var(--prose-width);
	}

	/* --------------------------------------------------------------------------
	   MAPLIBRE CHROME. maplibre-gl.css ships a light-theme popup — `#fff`
	   content and a `#fff` tip — and the app's text tokens are near-white, so
	   the default popup renders pale text on white and is effectively
	   unreadable. The same goes for the zoom control: white group, `#333`
	   icons. Both live in MapLibre's own DOM, outside Svelte's scoping, so the
	   overrides go through `:global()` anchored on `.map-shell` (MapLibre
	   appends popups and controls inside the map container, which is a
	   descendant). Tokens match InfoTooltip so a map popup reads like every
	   other floating panel in the app.
	   -------------------------------------------------------------------------- */
	.map-shell {
		/* Aliased because the tip repeats it across six anchor rules. */
		--map-popup-bg: var(--surface-card-elevated);
	}

	.map-shell :global(.maplibregl-popup) {
		/* Overrides the 12px/20px Helvetica stack .maplibregl-map cascades in. */
		font-family: var(--font-sans);
		line-height: var(--line-height-normal);
	}

	.map-shell :global(.maplibregl-popup-content) {
		padding: var(--space-3) var(--space-4);
		color: var(--text-primary);
		background: var(--map-popup-bg);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-hairline);
		box-shadow: var(--shadow-xl);
	}

	/* The tip is a CSS border triangle, so each anchor colours a different edge.
	   Repaint all six or the popup keeps a white spike on some placements. */
	.map-shell :global(.maplibregl-popup-anchor-top .maplibregl-popup-tip),
	.map-shell :global(.maplibregl-popup-anchor-top-left .maplibregl-popup-tip),
	.map-shell :global(.maplibregl-popup-anchor-top-right .maplibregl-popup-tip) {
		border-bottom-color: var(--map-popup-bg);
	}

	.map-shell :global(.maplibregl-popup-anchor-bottom .maplibregl-popup-tip),
	.map-shell :global(.maplibregl-popup-anchor-bottom-left .maplibregl-popup-tip),
	.map-shell :global(.maplibregl-popup-anchor-bottom-right .maplibregl-popup-tip) {
		border-top-color: var(--map-popup-bg);
	}

	.map-shell :global(.maplibregl-popup-anchor-left .maplibregl-popup-tip) {
		border-right-color: var(--map-popup-bg);
	}

	.map-shell :global(.maplibregl-popup-anchor-right .maplibregl-popup-tip) {
		border-left-color: var(--map-popup-bg);
	}

	.map-shell :global(.maplibregl-popup-close-button) {
		display: flex;
		align-items: center;
		justify-content: center;
		width: var(--size-icon-lg);
		height: var(--size-icon-lg);
		font-size: var(--font-size-base);
		line-height: 1;
		color: var(--text-muted);
		border-radius: var(--radius-hairline);
		transition:
			background-color var(--timing-fast) var(--easing-default),
			color var(--timing-fast) var(--easing-default);
	}

	.map-shell :global(.maplibregl-popup-close-button:hover) {
		color: var(--text-primary);
		background-color: var(--surface-hover);
	}

	.map-shell :global(.maplibregl-ctrl-group) {
		background: var(--surface-card-elevated);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-hairline);
		box-shadow: var(--shadow-md);
	}

	.map-shell :global(.maplibregl-ctrl-group button) {
		transition: background-color var(--timing-fast) var(--easing-default);
	}

	.map-shell :global(.maplibregl-ctrl-group button + button) {
		border-top-color: var(--border-default);
	}

	.map-shell :global(.maplibregl-ctrl-group button:hover) {
		background-color: var(--surface-hover);
	}

	/* The +/- glyphs are `#333` inside a background-image data URI, so there is
	   no fill to restyle — inverting is the only way to lift them off a dark
	   button. */
	.map-shell :global(.maplibregl-ctrl-group button .maplibregl-ctrl-icon) {
		filter: invert(1);
		opacity: 0.75;
		transition: opacity var(--timing-fast) var(--easing-default);
	}

	.map-shell :global(.maplibregl-ctrl-group button:hover .maplibregl-ctrl-icon) {
		opacity: 1;
	}

	.place-popup {
		font-family: var(--font-sans);
		min-width: 180px;
	}

	.popup-title {
		font-family: var(--font-display);
		font-size: var(--font-size-base);
		font-weight: var(--font-weight-semibold);
		line-height: var(--line-height-snug);
		/* Clears the absolutely-positioned close button. */
		padding-right: var(--space-5);
		margin-bottom: var(--space-1);
	}

	.popup-count {
		font-size: var(--font-size-xs);
		color: var(--text-secondary);
		padding-bottom: var(--space-2);
		margin-bottom: var(--space-2);
		border-bottom: 1px solid var(--border-subtle);
	}

	.popup-stats {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: var(--space-1) var(--space-3);
		font-size: var(--font-size-xs);
	}

	.popup-stats dt {
		color: var(--text-muted);
	}

	.popup-stats dd {
		font-variant-numeric: tabular-nums;
		font-weight: var(--font-weight-medium);
		text-align: right;
		color: var(--text-primary);
	}

	@media (prefers-reduced-motion: reduce) {
		.map-shell :global(.maplibregl-popup-close-button),
		.map-shell :global(.maplibregl-ctrl-group button),
		.map-shell :global(.maplibregl-ctrl-group button .maplibregl-ctrl-icon) {
			transition: none;
		}
	}
</style>
