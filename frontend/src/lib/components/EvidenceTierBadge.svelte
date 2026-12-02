<script lang="ts">
	import { TIER_LABELS } from '#lib/evidenceNotes.ts';
	import type { EvidenceTier } from '#lib/types.ts';

	/** Evidence-tier badge (evidence-tiers plan 7): the tier as a word, with
	 * its meaning as visible text, never colour alone. */
	let { tier, showDescription = false }: { tier: EvidenceTier; showDescription?: boolean } = $props();
	const info = $derived(TIER_LABELS[tier]);
</script>

<span class="tier tier-{tier}">{info.label}</span>
{#if showDescription}
	<span class="tier-description">{info.description}</span>
{/if}

<style>
	.tier {
		display: inline-block;
		font-size: var(--font-size-sm);
		font-weight: 600;
		padding: 0.1em 0.6em;
		border-radius: var(--radius-sm);
		border: 2px solid currentColor;
	}
	/* border styles differ too, so the tier never depends on colour alone */
	.tier-established {
		color: var(--color-success);
		border-style: solid;
	}
	.tier-emerging {
		color: var(--color-warning);
		border-style: dashed;
	}
	.tier-speculative {
		color: var(--color-text-muted);
		border-style: dotted;
	}
	.tier-description {
		margin-left: 0.5em;
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
</style>
