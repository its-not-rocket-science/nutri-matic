<script lang="ts">
	import EvidenceTierBadge from '#lib/components/EvidenceTierBadge.svelte';
	import { NOT_SPECIALIST_REVIEWED } from '#lib/evidenceNotes.ts';
	import type { EvidenceNoteSummary } from '#lib/types.ts';

	/** Evidence notes related to a food, on its detail page (evidence-tiers
	 * plan, PR 4). A separate block, never inside the nutrient bars, scores or
	 * recommendations. Established and emerging notes are listed; speculative
	 * ones only appear behind a collapsed "What's being studied" link, never
	 * inline (plan 2). Renders nothing when there are no notes. */
	let { notes }: { notes: EvidenceNoteSummary[] } = $props();
	const main = $derived(notes.filter((n) => n.tier !== 'speculative'));
	const speculative = $derived(notes.filter((n) => n.tier === 'speculative'));
</script>

{#if notes.length}
	<section class="card evidence-links">
		<h3>What the evidence says</h3>
		<p class="muted">Sourced notes on common claims about this food. General information, not medical advice.</p>
		{#if main.length}
			<ul>
				{#each main as note (note.slug)}
					<li>
						<span class="claim-label">Claim:</span>
						<a href="/evidence/{note.slug}">{note.title}</a>
						<EvidenceTierBadge tier={note.tier} />
						{#if !note.specialist_reviewed}<span class="muted note-review">{NOT_SPECIALIST_REVIEWED}</span>{/if}
					</li>
				{/each}
			</ul>
		{/if}
		{#if speculative.length}
			<details>
				<summary>What's being studied</summary>
				<p class="muted">Early research, mostly in cells, animals or small studies. Not ready to act on.</p>
				<ul>
					{#each speculative as note (note.slug)}
						<li><span class="claim-label">Claim:</span> <a href="/evidence/{note.slug}">{note.title}</a></li>
					{/each}
				</ul>
			</details>
		{/if}
	</section>
{/if}

<style>
	ul {
		padding-left: var(--space-4);
	}
	li {
		margin-bottom: var(--space-2);
	}
	li a {
		margin-right: var(--space-2);
	}
	.muted {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
	.note-review {
		display: block;
	}
	.claim-label {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
</style>
