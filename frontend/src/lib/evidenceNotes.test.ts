import { describe, expect, it } from 'vitest';
import { bodyBlocks, formatNoteDate, reviewStatusLabel, TIER_LABELS } from './evidenceNotes';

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
