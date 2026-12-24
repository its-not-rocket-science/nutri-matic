import type { EvidenceTier } from './types';

/** Tier wording from docs/plans/evidence-tiers-plan.md section 7. Always
 * shown as words, never colour alone. */
export const TIER_LABELS: Record<EvidenceTier, { label: string; description: string }> = {
	established: { label: 'Established', description: 'Backed by UK or international dietary guidelines.' },
	emerging: { label: 'Emerging', description: 'Promising evidence in people, but not settled.' },
	speculative: {
		label: 'Speculative',
		description: 'Early research, mostly in cells, animals or small studies. Not ready to act on.'
	}
};

export const DESIGN_LABELS: Record<string, string> = {
	guideline: 'Guideline',
	systematic_review: 'Systematic review',
	meta_analysis: 'Meta-analysis',
	narrative_review: 'Review',
	rct: 'Randomised trials',
	cohort: 'Cohort studies',
	case_control: 'Case-control studies',
	mechanistic: 'Mechanistic studies',
	animal: 'Animal studies',
	in_vitro: 'Lab (cell) studies'
};

export const NOT_MEDICAL_ADVICE =
	'General information about what research shows. Not medical advice, and not a substitute for advice from a health professional who knows your situation.';

export const NOT_SPECIALIST_REVIEWED = 'Not yet reviewed by a registered dietitian or nutritionist.';

/** The absence rule (plan 7): no note never means safe or debunked. */
export const ABSENCE_RULE =
	"If a food, nutrient or claim has no evidence note, it means we haven't reviewed it yet. It doesn't mean it's safe, unsafe, true or false.";

/** A note date ("2026-12-01") as "1 December 2026", in local time so the
 * day never shifts. */
export function formatNoteDate(iso: string): string {
	return new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
}

/** Short staleness label for lists of notes (plan 4.3), or null when the
 * note is current. Under review wins: it says someone is already on it. */
export function reviewStatusLabel(note: { review_overdue: boolean; under_review: boolean }): string | null {
	if (note.under_review) return 'Under review';
	if (note.review_overdue) return 'Review overdue';
	return null;
}

export type BodyBlock = { kind: 'paragraph'; text: string } | { kind: 'list'; items: string[] };

/** Splits a note body into paragraphs and "- " bullet lists. The backend
 * validator rejects HTML and links in bodies, and pages render these blocks
 * as text, so nothing here is ever treated as markup. */
export function bodyBlocks(body: string): BodyBlock[] {
	const blocks: BodyBlock[] = [];
	for (const chunk of body.replace(/\r\n/g, '\n').split(/\n\s*\n/)) {
		const lines = chunk.split('\n').map((l) => l.trim()).filter(Boolean);
		if (lines.length === 0) continue;
		let paragraph: string[] = [];
		let items: string[] = [];
		const flushParagraph = () => {
			if (paragraph.length) blocks.push({ kind: 'paragraph', text: paragraph.join(' ') });
			paragraph = [];
		};
		const flushList = () => {
			if (items.length) blocks.push({ kind: 'list', items });
			items = [];
		};
		for (const line of lines) {
			if (line.startsWith('- ')) {
				flushParagraph();
				items.push(line.slice(2).trim());
			} else {
				flushList();
				paragraph.push(line);
			}
		}
		flushParagraph();
		flushList();
	}
	return blocks;
}

/** "We aim to reply within N working days." for the configured reply time,
 * or null when none is set. One wording for every note and the policy
 * page, so they can't disagree. */
export function replyTargetText(days: number | null): string | null {
	if (!days) return null;
	return `We aim to reply within ${days} working ${days === 1 ? 'day' : 'days'}.`;
}

/** A plain mailto: link to the corrections address, or null when none is
 * set. % is escaped for the same reason as in reportProblemHref. */
export function correctionsMailto(email: string | null): string | null {
	if (!email) return null;
	return `mailto:${email.replaceAll('%', '%25')}`;
}

/** A mailto: link for "Report a problem with this note" (plan 4.3), or null
 * when no corrections address is set. The subject names the note and the
 * evidence notes version, so a report says which wording it is about.
 * Nothing about the reader is added: they write the rest themselves. */
export function reportProblemHref(note: {
	slug: string;
	title: string;
	evidence_notes_version: string;
	corrections_email: string | null;
}): string | null {
	if (!note.corrections_email) return null;
	const subject = `Evidence note problem: ${note.slug} (version ${note.evidence_notes_version})`;
	const body = [
		`Note: ${note.title}`,
		'',
		'What is wrong or unclear?',
		'',
		'',
		'Is there a source that shows it? (A link or reference helps.)',
		''
	].join('\n');
	// The backend only serves plain addresses; escaping % as well means an
	// email app can never decode the address into a different mailbox.
	const to = note.corrections_email.replaceAll('%', '%25');
	return `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
