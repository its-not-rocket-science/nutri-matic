import { describe, expect, it } from 'vitest';
import {
	bodyBlocks,
	correctionsMailto,
	formatNoteDate,
	replyTargetText,
	reportProblemHref,
	reviewStatusLabel,
	TIER_LABELS
} from './evidenceNotes';

describe('bodyBlocks', () => {
	it('joins wrapped lines into paragraphs split by blank lines', () => {
		expect(bodyBlocks('One line\ncontinues.\n\nSecond paragraph.')).toEqual([
			{ kind: 'paragraph', text: 'One line continues.' },
			{ kind: 'paragraph', text: 'Second paragraph.' }
		]);
	});

	it('turns "- " lines into a list, next to a paragraph', () => {
		expect(bodyBlocks('Intro:\n- first\n- second\n\nAfter.')).toEqual([
			{ kind: 'paragraph', text: 'Intro:' },
			{ kind: 'list', items: ['first', 'second'] },
			{ kind: 'paragraph', text: 'After.' }
		]);
	});

	it('handles Windows line endings and stray blank lines', () => {
		expect(bodyBlocks('\r\nA.\r\n\r\n\r\nB.\r\n')).toEqual([
			{ kind: 'paragraph', text: 'A.' },
			{ kind: 'paragraph', text: 'B.' }
		]);
	});

	it('keeps markup-looking text as plain text', () => {
		expect(bodyBlocks('3 < 4 and <b>')).toEqual([{ kind: 'paragraph', text: '3 < 4 and <b>' }]);
	});
});

describe('reviewStatusLabel', () => {
	it('is null for a current note', () => {
		expect(reviewStatusLabel({ review_overdue: false, under_review: false })).toBeNull();
	});

	it('flags an overdue note', () => {
		expect(reviewStatusLabel({ review_overdue: true, under_review: false })).toBe('Review overdue');
	});

	it('prefers "Under review" when a re-review is under way', () => {
		expect(reviewStatusLabel({ review_overdue: true, under_review: true })).toBe('Under review');
		expect(reviewStatusLabel({ review_overdue: false, under_review: true })).toBe('Under review');
	});
});

describe('formatNoteDate', () => {
	it('writes the date out in full, on the same day', () => {
		expect(formatNoteDate('2026-12-01')).toBe('1 December 2026');
	});
});

describe('TIER_LABELS', () => {
	it('names every tier in words', () => {
		expect(Object.keys(TIER_LABELS)).toEqual(['established', 'emerging', 'speculative']);
		for (const t of Object.values(TIER_LABELS)) expect(t.label.length).toBeGreaterThan(0);
	});
});

describe('reportProblemHref', () => {
	const note = {
		slug: 'salt-and-blood-pressure',
		title: '"Salt & you"',
		evidence_notes_version: '1.6.0',
		corrections_email: 'corrections@example.org'
	};

	it('is null without a corrections address', () => {
		expect(reportProblemHref({ ...note, corrections_email: null })).toBeNull();
	});

	it('names the note and version in the subject', () => {
		const url = new URL(reportProblemHref(note)!);
		expect(url.protocol).toBe('mailto:');
		expect(url.pathname).toBe('corrections@example.org');
		expect(url.searchParams.get('subject')).toBe('Evidence note problem: salt-and-blood-pressure (version 1.6.0)');
	});

	it('escapes % in the address so it cannot be decoded into another mailbox', () => {
		const href = reportProblemHref({ ...note, corrections_email: 'reports%41@example.org' })!;
		expect(href.startsWith('mailto:reports%2541@example.org?')).toBe(true);
		expect(decodeURIComponent(new URL(href).pathname)).toBe('reports%41@example.org');
	});

	it('encodes the body so the title cannot add headers', () => {
		const href = reportProblemHref(note)!;
		expect(href.match(/&/g)).toHaveLength(1);
		const body = new URL(href).searchParams.get('body')!;
		expect(body).toContain('Note: "Salt & you"');
		expect(body).toContain('What is wrong or unclear?');
	});
});

describe('replyTargetText', () => {
	it('words the configured reply time in working days', () => {
		expect(replyTargetText(10)).toBe('We aim to reply within 10 working days.');
		expect(replyTargetText(1)).toBe('We aim to reply within 1 working day.');
	});

	it('says nothing when no reply time is set', () => {
		expect(replyTargetText(null)).toBeNull();
		expect(replyTargetText(0)).toBeNull();
	});
});

describe('correctionsMailto', () => {
	it('links to the configured address', () => {
		expect(correctionsMailto('corrections@example.org')).toBe('mailto:corrections@example.org');
	});

	it('gives no link without an address', () => {
		expect(correctionsMailto(null)).toBeNull();
		expect(correctionsMailto('')).toBeNull();
	});

	it('escapes % so an email app cannot decode it into another mailbox', () => {
		expect(correctionsMailto('a%40b@example.org')).toBe('mailto:a%2540b@example.org');
	});
});
