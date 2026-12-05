<script lang="ts">
	import { page } from '$app/state';
	import { api, HttpError } from '#lib/api.ts';
	import EvidenceNote from '#lib/components/EvidenceNote.svelte';
	import EvidenceNoteWithdrawn from '#lib/components/EvidenceNoteWithdrawn.svelte';
	import type { EvidenceNote as Note, WithdrawnEvidenceNote } from '#lib/types.ts';

	/** One evidence note, or why it was withdrawn. 404 means the feature is
	 * off, or the note isn't published; both read the same to the visitor. */
	let note = $state<Note | WithdrawnEvidenceNote | null>(null);
	const pageTitle = $derived(
		!note
			? 'What the evidence says'
			: note.status === 'withdrawn'
				? `${note.title} — withdrawn evidence note`
				: `${note.title} — what the evidence says`
	);
	let notFound = $state(false);
	let error: string | null = $state(null);
	let loading = $state(true);

	// SvelteKit reuses this component when only the slug changes, so load on
	// every slug change (not onMount), reset the previous note's state, and
	// ignore a response for a slug the visitor has already left.
	$effect(() => {
		const slug = page.params.slug ?? '';
		let current = true;
		note = null;
		notFound = false;
		error = null;
		loading = true;
		api.getEvidenceNote(slug)
			.then((result) => {
				if (current) note = result;
			})
			.catch((e) => {
				if (!current) return;
				if (e instanceof HttpError && e.status === 404) notFound = true;
				else error = e instanceof Error ? e.message : String(e);
			})
			.finally(() => {
				if (current) loading = false;
			});
		return () => {
			current = false;
		};
	});
</script>

<svelte:head>
	<title>{pageTitle} — Nutri-Matic</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<p><a href="/evidence">All evidence notes</a></p>

{#if loading}
	<p>Loading…</p>
{:else if notFound}
	<p>This evidence note isn't available.</p>
{:else if error}
	<p class="error">{error}</p>
{:else if note?.status === 'withdrawn'}
	<EvidenceNoteWithdrawn {note} />
{:else if note}
	<EvidenceNote {note} />
{/if}
