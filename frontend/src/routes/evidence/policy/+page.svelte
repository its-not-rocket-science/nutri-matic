<script lang="ts">
	import { NOT_MEDICAL_ADVICE } from '#lib/evidenceNotes.ts';

	/** How evidence notes are written, reviewed and corrected: the public
	 * corrections policy, a launch gate in DEPLOYMENT.md ("Evidence notes in
	 * production"). Static text: the reply time is the one each note shows
	 * under its "Report a problem" link (EVIDENCE_CORRECTIONS_RESPONSE_DAYS),
	 * so this page never states a number that could drift from it. Every
	 * statement here describes what the repository enforces or the owner
	 * has decided (backend/app/evidence_notes/schema.py,
	 * backend/app/evidence_notes/notes/README.md, plan sections 4 and 5). */
</script>

<svelte:head>
	<title>How we write and correct evidence notes — Nutri-Matic</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<article class="policy">
	<h1>How we write and correct evidence notes</h1>
	<p><a href="/evidence">All evidence notes</a></p>

	<p class="intro">
		Evidence notes explain what research shows about common nutrition claims. This page explains how
		we choose sources, who reviews a note, and what happens when someone tells us a note is wrong.
	</p>

	<section id="sources">
		<h2>Where the evidence comes from</h2>
		<p>
			Notes rely on primary sources: guidelines from UK and international advisory bodies, systematic
			reviews and meta-analyses, trials, and studies that follow people over time. Each source is
			listed on the note with what we used it for, and where it matters, how much of it we read.
			Our more recent notes also record each study's funding and declared interests, or say that we
			couldn't check them.
		</p>
		<p>
			We don't use news articles, social media, videos, podcasts or press releases as evidence.
			Studies in cells or animals are labelled as such, and are never treated as showing what happens
			in people.
		</p>
	</section>

	<section id="review">
		<h2>Who reviews a note</h2>
		<p>
			Every published note has been reviewed for its sources and wording, and shows the date of that
			review. Unless a note says otherwise, it has not been reviewed by a registered dietitian or
			nutritionist, and it says so. Notes on supplements, pregnancy, children, medical conditions or
			eating disorders, or where being wrong could cause more harm, can't be published without that
			specialist review.
		</p>
		<p>
			Each note has a next review date: within one year for Emerging and Speculative notes, and within
			two years for Established ones. If a review is late, the note says so. A note more than six
			months overdue must be reviewed again or withdrawn.
		</p>
		<p>
			Notes are the same for everyone. They are never personalised, and they never change the scores,
			gaps or suggestions elsewhere in the app.
		</p>
	</section>

	<section id="report">
		<h2>Reporting a problem</h2>
		<p>
			At the bottom of each note is a link, <strong>Report a problem with this note</strong>. It opens
			your email app with the note's name and version already filled in. Tell us what you think is
			wrong or unclear and, if you can, a source that shows it. You don't need an account.
		</p>
		<p>
			Each note shows our target time for a first reply under that link. That is when we aim to reply,
			even if only to say we're looking into it. It is not a promise that the note will be changed, or
			that any change will be made within that time. Checking a source properly can take longer.
		</p>
	</section>

	<section id="what-happens">
		<h2>What happens next</h2>
		<ul>
			<li>
				We check your report against the note's sources and any source you send. A report is a reason
				to look again, not evidence in itself, so we may conclude the note is right. If so, we'll
				tell you why.
			</li>
			<li>
				If checking will take a while, the note may show an <strong>Under review</strong> notice
				until we've finished.
			</li>
			<li>
				If the note needs to change, we change it openly. Every change is listed with its date
				under "Changes to this note". A correction to what the note says, or a change to its
				verdict or evidence rating, also shows an "Updated on" date near the top.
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
		margin-top: var(--space-5, 2rem);
	}
	li {
		margin-bottom: var(--space-2);
	}
	.muted {
		font-size: var(--font-size-sm);
		color: var(--color-text-muted);
	}
</style>
