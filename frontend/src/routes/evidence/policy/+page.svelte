<script lang="ts">
	import { onMount } from 'svelte';
	import { api, HttpError } from '#lib/api.ts';
	import { correctionsMailto, NOT_MEDICAL_ADVICE, replyTargetText } from '#lib/evidenceNotes.ts';
	import type { EvidencePolicy } from '#lib/types.ts';

	/** How evidence notes are written, reviewed and corrected: the public
	 * corrections policy, a launch gate in DEPLOYMENT.md ("Evidence notes in
	 * production").
	 *
	 * Gated like the index and note pages: nothing below the heading is
	 * shown until GET /api/evidence-notes/policy answers, and that answers
	 * 404 while EVIDENCE_NOTES_ENABLED is off. The corrections address and
	 * reply time come from that response, which reads the same settings as
	 * each note's report link, so this page never states its own.
	 *
	 * Every statement here describes what the repository enforces or the
	 * owner has decided (backend/app/evidence_notes/schema.py,
	 * backend/app/evidence_notes/notes/README.md, plan sections 4 and 5). */
	let policy = $state<EvidencePolicy | null>(null);
	let unavailable = $state(false);
	let error: string | null = $state(null);
	let loading = $state(true);
	let canCopy = $state(false);
	let copyStatus = $state('');

	const mailto = $derived(correctionsMailto(policy?.corrections_email ?? null));
	const replyTarget = $derived(replyTargetText(policy?.corrections_response_days ?? null));

	onMount(async () => {
		canCopy = typeof navigator !== 'undefined' && !!navigator.clipboard;
		try {
			policy = await api.getEvidencePolicy();
		} catch (e) {
			if (e instanceof HttpError && e.status === 404) unavailable = true;
			else error = e instanceof Error ? e.message : String(e);
		} finally {
			loading = false;
		}
	});

	async function copyAddress() {
		if (!policy?.corrections_email) return;
		try {
			await navigator.clipboard.writeText(policy.corrections_email);
			copyStatus = 'Address copied.';
		} catch {
			copyStatus = 'Could not copy. Select the address to copy it.';
		}
	}
</script>

<svelte:head>
	<title>How we write and correct evidence notes — Nutri-Matic</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<article class="policy">
	<h1>How we write and correct evidence notes</h1>
	<p><a href="/evidence">All evidence notes</a></p>

	{#if loading}
		<p>Loading…</p>
	{:else if unavailable}
		<p>Evidence notes aren't available yet.</p>
	{:else if error}
		<p class="error">{error}</p>
	{:else if policy}
		<p class="intro">
			Evidence notes explain what research shows about common nutrition claims. This page explains
			how we choose sources, who reviews a note, and what happens when someone tells us a note is
			wrong.
		</p>

		<section id="sources">
			<h2>Where the evidence comes from</h2>
			<p>
				Notes rely on scientific research and authoritative guidelines: guidance from UK and
				international advisory bodies, systematic reviews and meta-analyses, trials, and studies that
				follow people over time. Each source is listed on the note with what we used it for, and where
				it matters, how much of it we read. Our more recent notes also record each study's funding and
				declared interests, or say that we couldn't check them.
			</p>
			<p>
				We don't use news articles, social media, videos, podcasts or press releases as evidence.
				Studies in cells or animals are labelled as such, and are never treated as showing what
				happens in people.
			</p>
		</section>

		<section id="review">
			<h2>Who reviews a note</h2>
			<p>
				Every published note has been reviewed for its sources and wording, and shows the date of
				that review. Unless a note says otherwise, it has not been reviewed by a registered dietitian
				or nutritionist, and it says so. Notes on supplements, pregnancy, children, medical conditions
				or eating disorders, or where being wrong could cause more harm, can't be published without
				that specialist review.
			</p>
			<p>
				Each note has a next review date: within one year for Emerging and Speculative notes, and
				within two years for Established ones. If a review is late, the note says so. A note more
				than six months overdue must be reviewed again or withdrawn.
			</p>
			<p>
				Notes are the same for everyone. They are never personalised, and they never change the
				scores, gaps or suggestions elsewhere in the app.
			</p>
		</section>

		<section id="report">
			<h2>Reporting a problem</h2>
			{#if mailto && policy.corrections_email}
				<p>
					At the bottom of each note is a link, <strong>Report a problem with this note</strong>. It
					opens your email app with the note's name and version already filled in. Tell us what you
					think is wrong or unclear and, if you can, a source that shows it. You don't need an
					account.
				</p>
				<p>
					You can also write to us at
					<a class="address" href={mailto}>{policy.corrections_email}</a>{#if canCopy}
						<button type="button" class="copy" onclick={copyAddress}>Copy address</button>{/if}.
					Please say which note you mean.
				</p>
				<p class="muted" role="status" aria-live="polite">{copyStatus}</p>
				<p>
					{#if replyTarget}
						{replyTarget} That is a target for a first reply, even if only to say we're looking into
						it. It is not a promise that the note will be changed, or that any change will be made
						within that time.
					{:else}
						We aim to send a first reply, even if only to say we're looking into it. That is not a
						promise that the note will be changed.
					{/if}
					Checking a source properly can take longer.
				</p>
				<p>
					We may consider duplicate reports together. We may not reply to spam, abusive messages, or
					repeated messages that raise no new evidence.
				</p>
			{:else}
				<p>
					We aren't taking reports by email yet. When we are, this section will give the address, and
					each note will have a link to report a problem with it.
				</p>
			{/if}
		</section>

		<section id="what-happens">
			<h2>What happens next</h2>
			<ul>
				<li>
					We assess reports against the evidence, including any relevant sources you provide. A
					report is a reason to look again, not evidence in itself. We may conclude that the available
					evidence does not warrant a change. Where appropriate, we aim to explain our decision.
				</li>
				<li>
					If checking will take a while, the note may show an <strong>Under review</strong> notice
					until we've finished.
				</li>
				<li>
					If the note needs correcting, or another substantive change, we make it openly: it is listed
					with its date under "Changes to this note". A correction, or a change to a note's verdict or
					evidence rating, also shows an "Updated on" date near the top. Small edits that don't change
					what a note says, such as fixing a typo, may not be listed.
				</li>
				<li>
					If a note can no longer stand, we withdraw it. Its address stays, with the date and a short
					reason, so links to it still explain what happened.
				</li>
				<li>
					We describe the problem, not who reported it. Reporters' names and email addresses are never
					published in a note or its list of changes.
				</li>
			</ul>
		</section>
	{/if}

	<p class="muted">{NOT_MEDICAL_ADVICE}</p>
</article>

<style>
	.policy {
		max-width: 40rem;
	}
	.intro {
		color: var(--color-text-muted);
	}
	section {
		margin-top: var(--space-5);
	}
	li {
		margin-bottom: var(--space-2);
	}
	.address {
		overflow-wrap: anywhere;
		user-select: all;
	}
	.copy {
		margin-left: var(--space-2);
		font-size: var(--font-size-sm);
	}
	.muted {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
	.muted:empty {
		display: none;
	}
</style>
