<script lang="ts">
	import { onMount } from 'svelte';
	import { api, HttpError } from '#lib/api.ts';
	import EvidenceTierBadge from '#lib/components/EvidenceTierBadge.svelte';
	import { ABSENCE_RULE, NOT_MEDICAL_ADVICE, NOT_SPECIALIST_REVIEWED, reviewStatusLabel } from '#lib/evidenceNotes.ts';
	import type { EvidenceNoteSummary } from '#lib/types.ts';

	/** Evidence notes index (evidence-tiers plan, PR 2). Public, and behind
	 * the backend's EVIDENCE_NOTES_ENABLED flag: while it is off the API
	 * answers 404 and this page says notes aren't available. Not in the
	 * sitemap; the site menu links here only once the API serves notes
	 * (+layout.svelte). */
	let notes: EvidenceNoteSummary[] = $state([]);
	let unavailable = $state(false);
	let error: string | null = $state(null);
	let loading = $state(true);

	onMount(async () => {
		try {
			notes = await api.listEvidenceNotes();
		} catch (e) {
			if (e instanceof HttpError && e.status === 404) unavailable = true;
			else error = e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	});
</script>

<svelte:head>
	<title>What the evidence says — Nutri-Matic</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<h1>What the evidence says</h1>
<p class="intro">
	Short, sourced notes on common nutrition claims: what the research shows, how strong it is, and what
	isn't known yet. Each note cites guidelines and studies, not influencers.
</p>

{#if loading}
	<p>Loading…</p>
{:else if unavailable}
	<p>Evidence notes aren't available yet.</p>
{:else if error}
	<p class="error">{error}</p>
{:else if notes.length === 0}
	<p>No evidence notes have been published yet.</p>
{:else}
	<ul class="notes">
		{#each notes as note (note.slug)}
			<li>
				<span class="claim-label">Claim:</span>
				<a href="/evidence/{note.slug}">{note.title}</a>
				<EvidenceTierBadge tier={note.tier} />
				{#if reviewStatusLabel(note)}<span class="review-status">{reviewStatusLabel(note)}</span>{/if}
				{#if !note.specialist_reviewed}<span class="muted">{NOT_SPECIALIST_REVIEWED}</span>{/if}
			</li>
		{/each}
	</ul>
	<p><a href="/evidence/policy">How we write and correct these notes</a></p>
{/if}

<p class="muted">{ABSENCE_RULE}</p>
<p class="muted">{NOT_MEDICAL_ADVICE}</p>

<style>
	.intro {
		max-width: 40rem;
		color: var(--color-text-muted);
	}
	.notes {
		list-style: none;
		padding: 0;
		max-width: 40rem;
	}
	.notes li {
		padding: var(--space-3) 0;
		border-bottom: 1px solid var(--color-border);
	}
	.notes a {
		margin-right: var(--space-2);
	}
	.review-status {
		margin-left: var(--space-2);
		font-size: var(--font-size-sm);
		font-weight: 600;
	}
	.claim-label {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
	.notes .muted {
		display: block;
		margin-top: var(--space-1);
	}
	.muted {
		max-width: 40rem;
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
</style>
