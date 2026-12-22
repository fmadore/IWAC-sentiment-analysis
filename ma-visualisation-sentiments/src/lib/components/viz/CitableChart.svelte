<script lang="ts">
	import { Chart } from 'svelte-echarts';
	import type { ComponentProps } from 'svelte';
	import type { EChartsOption, LegendComponentOption } from 'echarts';
	import { chartInteractionsState } from '#lib/stores/chart-interactions.svelte.js';
	import { uiState } from '#lib/stores/ui.svelte.js';
	import { prefersReducedMotion } from 'svelte/motion';

	/**
	 * How long a zoom must hold still before it reaches the URL. ECharts fires
	 * `datazoom` on every frame of a drag, and each write used to add a history
	 * entry: one drag cost about thirty presses of Back.
	 */
	const ZOOM_SETTLE_MS = 250;

	interface CitableChartProps extends ComponentProps<typeof Chart> {
		chartId: string;
		/**
		 * The full legend, when the chart lists only the series the current
		 * filters leave. Links store hidden series as positions, and a position
		 * in a filtered list names a different series under another filter.
		 */
		legendOrder?: readonly string[];
	}
	let { chartId, options, legendOrder, ...props }: CitableChartProps = $props();
	const interaction = $derived(chartInteractionsState[uiState.activeView]?.[chartId]);
	const legends = $derived(
		Array.isArray(options.legend) ? options.legend : options.legend ? [options.legend] : []
	);
	const names = $derived.by(() => {
		const declared = legends.flatMap((legend) =>
			(legend.data ?? []).map((entry) => (typeof entry === 'string' ? entry : (entry.name ?? '')))
		);
		if (declared.length > 0) return declared;
		// ECharts also generates legends implicitly from series and pie-slice names.
		const series = Array.isArray(options.series)
			? options.series
			: options.series
				? [options.series]
				: [];
		return series.flatMap((item) =>
			item.type === 'pie'
				? (item.data ?? []).flatMap((datum) =>
						datum && typeof datum === 'object' && 'name' in datum ? [String(datum.name)] : []
					)
				: item.name
					? [String(item.name)]
					: []
		);
	});
	/** The list that hidden positions index: the stable one when there is one. */
	const positions = $derived<readonly string[]>(legendOrder ?? names);
	const restoredOptions = $derived.by((): EChartsOption => {
		const hidden = interaction?.hidden;
		const legend = legends.map((item): LegendComponentOption => ({
			...item,
			...(hidden
				? {
						selected: Object.fromEntries(
							names.map((name) => [name, !hidden.includes(positions.indexOf(name))])
						)
					}
				: {})
		}));
		const zoom = interaction?.zoom;
		const dataZoom =
			options.dataZoom && (Array.isArray(options.dataZoom) ? options.dataZoom : [options.dataZoom]);
		return {
			...options,
			...(prefersReducedMotion.current ? { animation: false } : {}),
			...(options.legend ? { legend } : {}),
			...(dataZoom && zoom
				? { dataZoom: dataZoom.map((item) => ({ ...item, start: zoom[0], end: zoom[1] })) }
				: {})
		};
	});
	function save(patch: { hidden?: number[]; zoom?: [number, number] }) {
		const view = uiState.activeView;
		chartInteractionsState[view] ??= {};
		chartInteractionsState[view][chartId] = { ...interaction, ...patch };
	}
	function legendChanged(event: unknown) {
		const { selected } = event as { selected?: Record<string, boolean> };
		if (!selected) return;
		const before = interaction?.hidden ?? [];
		save({
			hidden: positions.flatMap((name, i) =>
				// A series the filters currently remove keeps whatever it was set to.
				(name in selected ? !selected[name] : before.includes(i)) ? [i] : []
			)
		});
	}

	let zoomTimer: ReturnType<typeof setTimeout> | undefined;
	// A restore, a reset or an unmount supersedes a zoom still settling.
	$effect(() => {
		void interaction;
		return () => clearTimeout(zoomTimer);
	});
	function zoomChanged(event: unknown) {
		const data = event as {
			start?: number;
			end?: number;
			batch?: { start: number; end: number }[];
		};
		const { start, end } = data.batch?.[0] ?? data;
		if (typeof start === 'number' && typeof end === 'number') {
			const zoom: [number, number] = [Number(start.toFixed(3)), Number(end.toFixed(3))];
			clearTimeout(zoomTimer);
			zoomTimer = setTimeout(() => save({ zoom }), ZOOM_SETTLE_MS);
		}
	}
</script>

<Chart
	{...props}
	options={restoredOptions}
	silent={true}
	onlegendselectchanged={legendChanged}
	ondatazoom={zoomChanged}
/>
