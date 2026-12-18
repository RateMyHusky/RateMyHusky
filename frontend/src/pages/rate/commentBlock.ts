import type { BlockRule } from '../../api/api';

/* What the blocked-comment sheet says for each rule. No rule means the moderation model blocked it. */
const REASONS: Record<BlockRule, string> = {
  email: "Comments can't include email addresses, so nobody's contact details end up public. Remove the highlighted part and submit again.",
  link: "Comments can't include links or web addresses. Remove the highlighted part and submit again.",
  phone: "Comments can't include phone numbers, so nobody's contact details end up public. Remove the highlighted part and submit again.",
  promo: "Comments can't include promo or referral codes. Remove the highlighted part and submit again.",
  mash: 'The highlighted part looks like random keys. Write a few words about the class instead.',
};

/* The red line under the textarea after "Edit comment". */
const HINTS: Record<BlockRule, string> = {
  email: 'Remove the email address, then submit again.',
  link: 'Remove the link, then submit again.',
  phone: 'Remove the phone number, then submit again.',
  promo: 'Remove the promo code, then submit again.',
  mash: 'Replace the random keys with a few words, then submit again.',
};

export const blockReason = (rule?: BlockRule) =>
  (rule && REASONS[rule]) || "This comment may break our comment rules, so it can't be posted as written.";

export const blockHint = (rule?: BlockRule) => (rule && HINTS[rule]) || 'Edit your comment, then submit again.';

// The server widens a match to its whole word, so a letter or digit right beside an occurrence means
// it sits inside a longer word the rule didn't match (617-555-0123 inside 1617-555-01234).
const inWord = (ch: string | undefined) => !!ch && /[A-Za-z0-9]/.test(ch);

/* Every occurrence of every match as [start, end), found by text (never by the server's offsets,
   which count characters differently). Where two overlap, the longer wins; sorted by start. */
function hits(comment: string, matches: string[]): [number, number][] {
  const found: [number, number][] = [];
  for (const m of matches) {
    if (!m) continue;
    for (let i = comment.indexOf(m); i !== -1; i = comment.indexOf(m, i + 1)) {
      if (!inWord(comment[i - 1]) && !inWord(comment[i + m.length])) found.push([i, i + m.length]);
    }
  }
  found.sort((a, b) => (b[1] - b[0]) - (a[1] - a[0]));
  const kept: [number, number][] = [];
  for (const [s, e] of found) {
    if (kept.every(([ks, ke]) => e <= ks || s >= ke)) kept.push([s, e]);
  }
  return kept.sort((a, b) => a[0] - b[0]);
}

/* The whole comment in order, split so each hit is its own part. */
export function highlightParts(comment: string, matches: string[]): { text: string; hit: boolean }[] {
  const parts: { text: string; hit: boolean }[] = [];
  let at = 0;
  for (const [s, e] of hits(comment, matches)) {
    if (s > at) parts.push({ text: comment.slice(at, s), hit: false });
    parts.push({ text: comment.slice(s, e), hit: true });
    at = e;
  }
  if (at < comment.length || !parts.length) parts.push({ text: comment.slice(at), hit: false });
  return parts;
}

/* The earliest hit, for setSelectionRange; null when the comment no longer holds any match. */
export function firstMatchRange(comment: string, matches: string[]): [number, number] | null {
  return hits(comment, matches)[0] ?? null;
}
