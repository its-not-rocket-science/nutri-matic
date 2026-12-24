<script lang="ts">
	import EvidenceTierBadge from '#lib/components/EvidenceTierBadge.svelte';
	import {
		bodyBlocks,
		DESIGN_LABELS,
		formatNoteDate as formatDate,
		NOT_MEDICAL_ADVICE,
		NOT_SPECIALIST_REVIEWED,
		reportProblemHref
	} from '#lib/evidenceNotes.ts';
	import type { EvidenceNote } from '#lib/types.ts';

	/** One evidence note, in the plan's fixed order (evidence-tiers plan 7):
	 * claim, short answer, evidence, agreement, what we don't know, who
	 * should take care, sources, further viewing, review line. Every field is
	 * rendered as text; the body is split into paragraphs and bullets, never
	 * parsed as markup. Deliberately not used inside recommendations, the
	 * Today gap card or nutrient bars (plan 2.1). */
	let { note }: { note: EvidenceNote } = $props();
	const blocks = $derived(bodyBlocks(note.body));
	const reportHref = $derived(reportProblemHref(note));
</script>

<article class="evidence-note">
	<header>
		<p class="claim-label">Claim</p>
		<h1>{note.title}</h1>
		<p class="tier-line"><EvidenceTierBadge tier={note.tier} showDescription /></p>
		<p class="claim">{note.claim_statement}</p>
		{#if note.updated_on}<p class="muted">Updated on {formatDate(note.updated_on)}.</p>{/if}
		{#if note.under_review_since}
			<p class="notice">
				<strong>Under review</strong> since {formatDate(note.under_review_since)}. {note.under_review_reason}
				This note may change.
			</p>
		{:else if note.review_overdue}
			<p class="notice">
				<strong>Review overdue</strong> since {formatDate(note.next_review_date)}. This note may be out of date.
			</p>
		{/if}
	</header>

	<section>
		<h2>The short answer</h2>
		<p>{note.verdict_plain}</p>
	</section>

	{#if blocks.length}
		<section>
			<h2>In more detail</h2>
			{#each blocks as block, i (i)}
				{#if block.kind === 'paragraph'}
					<p>{block.text}</p>
				{:else}
					<ul>
						{#each block.items as item, j (j)}<li>{item}</li>{/each}
					</ul>
				{/if}
			{/each}
		</section>
	{/if}

	<section>
		<h2>How strong is the evidence?</h2>
		<ul class="breakdown">
			{#each note.evidence_breakdown as item, i (i)}
				<li><strong>{DESIGN_LABELS[item.design] ?? item.design}:</strong> {item.finding}</li>
			{/each}
		</ul>
	</section>

	<section>
		<h2>Where experts agree and disagree</h2>
		<p>{note.agreement}</p>
	</section>

	{#if note.known.length}
		<section>
			<h2>What we know</h2>
			<ul>
				{#each note.known as item, i (i)}<li>{item}</li>{/each}
			</ul>
		</section>
	{/if}

	<section>
		<h2>What we don't know</h2>
		<ul>
			{#each note.not_known as item, i (i)}<li>{item}</li>{/each}
		</ul>
	</section>

	{#if note.populations.length}
		<section>
			<h2>Who should take extra care</h2>
			<ul>
				{#each note.populations as item, i (i)}<li>{item}</li>{/each}
			</ul>
		</section>
	{/if}

	<section>
		<h2>Sources</h2>
		<ol class="sources">
			{#each note.sources as source, i (i)}
				<li>
					<a href={source.url} rel="noopener noreferrer" target="_blank">{source.citation}</a>
					<span class="muted">Used for: {source.used_for} Accessed {formatDate(source.accessed)}.</span>
				</li>
			{/each}
		</ol>
	</section>

	{#if note.further_viewing.length}
		<section>
			<h2>Further viewing</h2>
			<p class="muted">Not a source of evidence. We link it because it explains this topic clearly.</p>
			<ul>
				{#each note.further_viewing as item, i (i)}
					<li><a href={item.url} rel="noopener noreferrer" target="_blank">{item.title}</a> ({item.creator})</li>
				{/each}
			</ul>
		</section>
	{/if}

	<footer class="review">
		<p>
			{#if note.review_date}Reviewed for sources and wording on {formatDate(note.review_date)}.{/if}
			{#if note.specialist_reviewer_name}
				Reviewed by {note.specialist_reviewer_name}, {note.specialist_reviewer_credential}.
			{:else}
				{NOT_SPECIALIST_REVIEWED}
			{/if}
		</p>
		{#if note.review_overdue}
			<p>Review was due by {formatDate(note.next_review_date)}.</p>
		{:else}
			<p class="muted">Next review due by {formatDate(note.next_review_date)}.</p>
		{/if}
		{#if note.changelog.length}
			<details>
				<summary>Changes to this note</summary>
				<ul>
					{#each note.changelog as entry, i (i)}<li>{formatDate(entry.date)}: {entry.change}</li>{/each}
				</ul>
			</details>
		{/if}
		{#if reportHref}
			<p class="report">
				<a href={reportHref}>Report a problem with this note</a>
				<span class="muted">
					This opens your email app. Tell us what's wrong and, if you can, a source that shows it.
					{#if note.corrections_response_days}
						We aim to reply within {note.corrections_response_days}
						working {note.corrections_response_days === 1 ? 'day' : 'days'}.
					{/if}
				</span>
			</p>
		{/if}
		<p class="muted"><a href="/evidence/policy">How we write and correct evidence notes</a></p>
		<p class="disclaimer">{NOT_MEDICAL_ADVICE}</p>
	</footer>
</article>

<style>
	.evidence-note {
		max-width: 40rem;
	}
	.tier-line {
		margin: var(--space-2) 0;
	}
	.claim {
		color: var(--color-text-muted);
	}
	.claim-label {
		margin: 0;
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
		text-transform: uppercase;
		letter-spacing: 0.05em;
	}
	section {
		margin: var(--space-5) 0;
	}
	.breakdown li,
	.sources li {
		margin-bottom: var(--space-2);
	}
	.sources .muted {
		display: block;
	}
	.muted {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
	.review {
		border-top: 1px solid var(--color-border);
		margin-top: var(--space-6);
		padding-top: var(--space-3);
		font-size: var(--font-size-sm);
	}
	.notice {
		border-left: 3px solid var(--color-warning);
		padding: var(--space-2) var(--space-3);
		margin: var(--space-3) 0;
	}
	.report .muted {
		display: block;
	}
	.disclaimer {
		margin-top: var(--space-3);
		color: var(--color-text-muted);
	}
</style>
