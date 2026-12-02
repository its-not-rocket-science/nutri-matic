<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { api, HttpError } from '#lib/api.ts';
	import EvidenceNote from '#lib/components/EvidenceNote.svelte';
	import type { EvidenceNote as Note } from '#lib/types.ts';

	/** One evidence note. 404 means the feature is off, or the note isn't
	 * published; both read the same to the visitor. */
	let note: Note | null = $state(null);
	let notFound = $state(false);
	let error: string | null = $state(null);
	let loading = $state(true);

	onMount(async () => {
		try {
			note = await api.getEvidenceNote(page.params.slug ?? '');
		} catch (e) {
			if (e instanceof HttpError && e.status === 404) notFound = true;
			else error = e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	});
</script>

<svelte:head>
	<title>{note ? `${note.title} — what the evidence says` : 'What the evidence says'} — Nutri-Matic</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<p><a href="/evidence">All evidence notes</a></p>

{#if loading}
	<p>Loading…</p>
{:else if notFound}
	<p>This evidence note isn't available.</p>
{:else if error}
	<p class="error">{error}</p>
{:else if note}
	<EvidenceNote {note} />
{/if}
