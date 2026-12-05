<script lang="ts">
	import { formatNoteDate, NOT_MEDICAL_ADVICE } from '#lib/evidenceNotes.ts';
	import type { WithdrawnEvidenceNote } from '#lib/types.ts';

	/** What a withdrawn note's URL shows (evidence-tiers plan 4.3): the claim,
	 * when the note was withdrawn and why. The API sends nothing of the old
	 * content, so there is no verdict or tier here that could still be
	 * relied on. */
	let { note }: { note: WithdrawnEvidenceNote } = $props();
</script>

<article class="withdrawn">
	<p class="claim-label">Claim</p>
	<h1>{note.title}</h1>
	<p class="notice">
		<strong>We withdrew this evidence note on {formatNoteDate(note.withdrawn_on)}.</strong>
		{note.withdrawn_reason}
	</p>
	<p>Please don't rely on earlier copies of this note, including any you saved or shared.</p>
	<p><a href="/evidence">See the evidence notes we publish now</a></p>
	<p class="disclaimer">{NOT_MEDICAL_ADVICE}</p>
</article>

<style>
	.withdrawn {
		max-width: 40rem;
	}
	.claim-label {
		margin: 0;
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
		text-transform: uppercase;
		letter-spacing: 0.05em;
	}
	.notice {
		border-left: 3px solid var(--color-warning);
		padding: var(--space-2) var(--space-3);
		margin: var(--space-3) 0;
	}
	.disclaimer {
		margin-top: var(--space-5);
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
</style>
