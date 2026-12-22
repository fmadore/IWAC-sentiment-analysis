<!--
  ShareSwatch

  The colour key of one ShareBar segment, for ShareBar's own legend and for a
  table that stands in for it. A hatch marks a segment that is none of the named
  alternatives, so colour is never the only cue.
-->
<script lang="ts">
	interface ShareSwatchProps {
		/** Any CSS colour value; omitted for a neutral (patterned) segment. */
		color?: string;
		pattern?: 'solid' | 'hatch';
	}

	let { color, pattern = 'solid' }: ShareSwatchProps = $props();
</script>

<span class="swatch" data-pattern={pattern} style:--segment-color={color} aria-hidden="true"></span>

<style>
	.swatch {
		--segment-color: var(--surface-muted);
		display: inline-block;
		width: var(--space-3);
		height: var(--space-3);
		flex-shrink: 0;
		background: var(--segment-color);
		border: 1px solid var(--border-default);
	}

	.swatch[data-pattern='hatch'] {
		background: repeating-linear-gradient(
			135deg,
			var(--surface-muted) 0 3px,
			var(--border-strong) 3px 5px
		);
	}
</style>
