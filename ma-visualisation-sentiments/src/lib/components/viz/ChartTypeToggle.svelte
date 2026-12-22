<!--
  ChartTypeToggle Component

  Segmented control for switching a chart between rendering types
  (bar/pie, stacked-area/line). Owns the markup; the look is the shared
  `.segmented` control in styles/components.css.
-->
<script lang="ts">
	import type { Component } from 'svelte';

	interface ChartTypeOption {
		value: string;
		/** Translated button label */
		label: string;
		/** Lucide icon component rendered before the label */
		icon?: Component<{ size?: number | string }>;
	}

	interface ChartTypeToggleProps {
		options: ChartTypeOption[];
		/** Currently active option value */
		value: string;
		onChange: (value: string) => void;
		/** Accessible name for the toggle group (usually the chart title) */
		ariaLabel: string;
	}

	let { options, value, onChange, ariaLabel }: ChartTypeToggleProps = $props();
</script>

<div class="segmented chart-type-toggle" role="group" aria-label={ariaLabel}>
	{#each options as option (option.value)}
		<button
			type="button"
			class="segmented-btn"
			data-active={value === option.value}
			onclick={() => onChange(option.value)}
			aria-pressed={value === option.value}
		>
			{#if option.icon}<option.icon size={14} />{/if}
			<span>{option.label}</span>
		</button>
	{/each}
</div>
