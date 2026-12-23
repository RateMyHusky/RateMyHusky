// Pure helpers for the Ask widget: transcript persistence and disambiguation rewrites.
import type { AskCard, AskCards, AskPage, ChatProfessorMatch, ChatResponse } from '../api/api';

export type WidgetMsg = {
  id: number;
  from: 'bot' | 'user';
  text?: string;
  result?: ChatResponse;
  status?: number;
  askedAt?: number;
  question?: string;
  /** Professors already picked for this question (slugs), sent again with a later pick. */
  picks?: string[];
  /** The page the question was asked on, sent again with a pick or "No, other" from it. */
  page?: AskPage;
  /** The question it followed up on (previousQuestion when it was sent), sent again with a
      pick or "No, other" so a "his" or "this course" still has someone to refer to. */
  previous?: string;
};

export const TRANSCRIPT_KEY = 'ask_widget_v1';
export const TRANSCRIPT_MAX = 30;

const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
const isStr = (v: unknown): v is string => typeof v === 'string';
const listOf = (v: unknown, item: (x: Record<string, unknown>) => boolean) =>
  Array.isArray(v) && v.every((x) => isObj(x) && item(x));

/** True when AskAnswer can render `r` without throwing: the fields each mode dereferences
    are present with the right types. Modes AskAnswer reads only through `??` fallbacks
    (keyword, out_of_scope, thin_data, and any unknown mode) need just a string mode. */
export function isRenderableResult(r: unknown): r is ChatResponse {
  if (!isObj(r) || !isStr(r.mode)) return false;
  switch (r.mode) {
    case 'question':
      return isStr(r.answer)
        && (r.sources === undefined || listOf(r.sources, (s) => typeof s.source_id === 'number'))
        && (r.cited === undefined || Array.isArray(r.cited))
        && (r.course_code == null || isStr(r.course_code));
    case 'disambiguation':
      return isStr(r.message) && listOf(r.matches, (m) => isStr(m.name)
        && (m.slug === undefined || isStr(m.slug)) && (m.detail === undefined || isStr(m.detail)));
    case 'course_list':
      return isStr(r.answer)
        && listOf(r.courses, (c) => isStr(c.code) && (c.rating == null || typeof c.rating === 'number'));
    case 'course_teachers':
      return isStr(r.message) && isStr(r.course_code)
        && listOf(r.teachers, (t) => isStr(t.name) && typeof t.rating === 'number'
          && (t.slug == null || isStr(t.slug)) && (t.difficulty == null || typeof t.difficulty === 'number')
          && (t.last_reviewed === undefined || isStr(t.last_reviewed))
          && (t.teaching_next === undefined || typeof t.teaching_next === 'boolean'))
        && (r.upcoming_term === undefined || isStr(r.upcoming_term));
    case 'site_help':
      return isStr(r.answer) && listOf(r.links, (l) => isStr(l.href) && isStr(l.label))
        && (r.menu === undefined
          || listOf(r.menu, (m) => isStr(m.id) && isStr(m.title) && (m.group === undefined || isStr(m.group))));
    case 'site_help_choice':
      return isStr(r.message) && listOf(r.options, (o) => isStr(o.id) && isStr(o.title));
    case 'error':
      return isStr(r.message);
    default:
      return true;
  }
}

const optStr = (v: unknown) => v == null || isStr(v);
const optNum = (v: unknown) => v == null || typeof v === 'number';
const optStrs = (v: unknown) => v === undefined || (Array.isArray(v) && v.every(isStr));

/** The answer card a question result carries, or null when it has none or any part is the
    wrong shape (a cached or saved answer from another version, say). AskAnswer then shows the
    paragraph; a bad card never drops the message. */
export function usableCards(v: unknown): AskCards | null {
  if (!isObj(v) || !isStr(v.summary) || !Array.isArray(v.entities)) return null;
  const ok = v.entities.every((c) => isObj(c)
    && (c.kind === 'professor' || c.kind === 'course') && isStr(c.name)
    && optStr(c.department) && optStr(c.professor_slug) && optStr(c.course_code)
    && optStrs(c.courses) && optStrs(c.recent_professors)
    && optNum(c.rating) && optNum(c.difficulty) && optNum(c.would_take_again_pct) && optNum(c.total_reviews)
    && listOf(c.says, (s) => (s.source === 'rmp' || s.source === 'reddit') && isStr(s.text))
    && (c.points === undefined || listOf(c.points, (p) => (p.kind === 'point' || p.kind === 'side') && isStr(p.label) && isStr(p.text)))
    && (c.pick === undefined || typeof c.pick === 'boolean')
    && Array.isArray(c.source_ids) && c.source_ids.every((n) => typeof n === 'number'));
  return ok ? (v as AskCards) : null;
}

/** The pieces of a card's Ratings line, leaving out any value that's missing. */
export function ratingParts(c: AskCard): string[] {
  const parts: string[] = [];
  if (c.rating != null) parts.push(`${c.rating.toFixed(1)}/5 overall`);
  if (c.difficulty != null) parts.push(`${c.difficulty.toFixed(1)}/5 difficulty`);
  if (c.would_take_again_pct != null) parts.push(`${Math.round(c.would_take_again_pct)}% would take again`);
  // A count of 0 is no ratings (older cached cards can still carry it), so it shows nothing.
  if (c.total_reviews) parts.push(`${c.total_reviews} ${c.total_reviews === 1 ? 'rating' : 'ratings'}`);
  return parts;
}

/** A follow-up button in a bot reply: a help topic, or a name to re-ask with. */
export type AskOption = { id: string; title: string; group?: string };

/** Up to this many follow-ups show as chips. More would fill the panel (a phone shows
    little else), so a longer list becomes one dropdown per group instead. */
export const CHIP_LIMIT = 6;

export const usesDropdowns = (options: readonly unknown[]): boolean => options.length > CHIP_LIMIT;

/** A disambiguation reply's matches as buttons. The id is the slug when there is one, so
    two professors with the same name stay two buttons; the title adds what tells them
    apart. */
export function matchOptions(matches: readonly ChatProfessorMatch[]): AskOption[] {
  return matches.map((m) => ({
    id: m.slug ?? m.pick ?? m.name,
    // Parentheses, not a "·" separator: those wrap badly mid-item.
    title: m.detail ? `${m.name} (${m.detail})` : m.name,
  }));
}

/** The picks to send with a re-asked question: the ones the reply was answered with, plus
    the new one. A question names at most two professors, so the newest two are kept. */
export function nextPicks(earlier: readonly string[] | undefined, slug: string | undefined): string[] {
  const all = [...(earlier ?? []), ...(slug ? [slug] : [])];
  return all.filter((p, i) => all.indexOf(p) === i).slice(-2);
}

/** The professor or course page at `pathname` (/professors/:slug, /courses/:code), or
    undefined on any other page or a malformed address. */
export function askPage(pathname: string): AskPage | undefined {
  const m = /^\/(professors|courses)\/([^/]+)\/?$/.exec(pathname);
  if (!m) return undefined;
  let id: string;
  try {
    id = decodeURIComponent(m[2]);
  } catch {
    return undefined;
  }
  return m[1] === 'professors' ? { professor: id } : { course: id };
}

/** Questions to tap on a professor or course page, before anything is asked there. Each
    names no one, so the server reads it as about the page (with_page). */
export function pageSuggestions(page: AskPage | undefined): string[] {
  if (!page) return [];
  if ('professor' in page) return ['Is the workload heavy?', 'How are the exams?', 'Are the lectures clear?'];
  return ['Who is the best professor for this course?', 'Is the workload heavy?', 'How hard are the exams?'];
}

/** What an answer is about, for the questions to suggest after it: its one professor, else
    its course. undefined for anything but a fresh answer about exactly one of them (a "Lee
    vs Guha" answer has no one subject for "How are the exams?" to follow up on). */
export function answerTarget(m: WidgetMsg, now: number): AskPage | undefined {
  const r = m.result;
  if (m.from !== 'bot' || m.status !== 200 || !r || m.askedAt === undefined || now - m.askedAt > FOLLOW_UP_MS) return undefined;
  if (r.mode === 'course_teachers') return { course: r.course_code };
  if (r.mode !== 'question' || (r.entities?.length ?? 0) > 1) return undefined;
  if (r.professor_slug) return { professor: r.professor_slug };
  return r.course_code ? { course: r.course_code } : undefined;
}

// The topic a suggestion asks about, to leave out one the question already asked.
const TOPIC_WORDS = /\b(exam|workload|homework|lecture|grading|grade|curve|attendance|project|office hours|quiz|textbook|best|easiest)/i;
const EASIEST = 'Who is the easiest professor for this course?';

/** Up to n of a target's suggestions (or the page defaults) that the conversation hasn't
    asked: neither the same question nor the same topic as `asked`. After a "best professor"
    list, the easiest professor is the next question. */
export function nextSuggestions(all: readonly string[], asked: readonly string[], afterTeachers = false, n = 3): string[] {
  const askedText = asked.map((q) => q.toLowerCase());
  const topicAsked = (q: string) => {
    const t = TOPIC_WORDS.exec(q)?.[1]?.toLowerCase();
    return t !== undefined && askedText.some((a) => a.includes(t));
  };
  const pool = afterTeachers ? [EASIEST, ...all.filter((q) => !/best professor/i.test(q))] : [...all];
  return pool.filter((q) => !askedText.includes(q.toLowerCase()) && !topicAsked(q)).slice(0, n);
}

export const samePage = (a: AskPage | undefined, b: AskPage | undefined) =>
  JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** What a pick or "No, other" from a reply sends again with its question: past site help, on
    the same page, and following up on the same question. Without `previous`, "what about his
    grade distribution?" resent from the site-help prompt had no one for "his" to mean. */
export const resendOptions = (msg: WidgetMsg) => ({
  skipHelp: true,
  ...(msg.page ? { page: msg.page } : {}),
  ...(msg.previous ? { previous: msg.previous } : {}),
});

/** The questions answered on this page (or, with no page, off any page), for leaving asked
    suggestions out. Questions asked on other pages don't count: asking about Rachlin's exams
    shouldn't hide "How are the exams?" on every other professor's page. */
export const askedHere = (messages: readonly WidgetMsg[], page: AskPage | undefined) =>
  messages.filter((m) => m.from === 'bot' && samePage(m.page, page)).map((m) => m.question ?? '');

/** Whether anything in the transcript was asked on this page. */
export const askedOnPage = (messages: readonly WidgetMsg[], page: AskPage | undefined) =>
  messages.some((m) => m.from === 'bot' && m.page !== undefined && samePage(m.page, page));

/** How long an answer stays the one a follow-up builds on. */
export const FOLLOW_UP_MS = 30 * 60 * 1000;
const ANSWER_MODES = new Set(['question', 'course_teachers', 'course_list']);

/** The question a new one may follow up on: the latest reply's question as Ask understood it
    (its asked_as, else what was sent), when that reply was an answer from the last
    FOLLOW_UP_MS. A refusal, an error or a "which one?" as the latest reply means none, and so
    does a reply asked on another page: there the page, not the old question, says who "he"
    or "this course" is. */
export function previousQuestion(messages: readonly WidgetMsg[], now: number, page?: AskPage): string | undefined {
  const last = [...messages].reverse().find((m) => m.from === 'bot');
  if (!last || last.status !== 200 || !last.result || !ANSWER_MODES.has(last.result.mode)) return undefined;
  if (!samePage(last.page, page)) return undefined;
  if (last.askedAt === undefined || now - last.askedAt > FOLLOW_UP_MS) return undefined;
  const askedAs = (last.result as { asked_as?: unknown }).asked_as;
  return isStr(askedAs) && askedAs ? askedAs : last.question || undefined;
}

/** previousQuestion as of now, for a question being sent. */
export const previousQuestionNow = (messages: readonly WidgetMsg[], page?: AskPage) =>
  previousQuestion(messages, Date.now(), page);

const isPage = (v: unknown) =>
  isObj(v) && Object.keys(v).length === 1 && (isStr(v.professor) || isStr(v.course));

/** Options grouped by `group`, groups in the order they first appear; an option with no
    group goes under `fallback`. */
export function groupOptions(options: readonly AskOption[], fallback: string): { label: string; options: AskOption[] }[] {
  const groups = new Map<string, AskOption[]>();
  for (const o of options) {
    const label = o.group || fallback;
    const list = groups.get(label);
    if (list) list.push(o);
    else groups.set(label, [o]);
  }
  return [...groups].map(([label, opts]) => ({ label, options: opts }));
}

/** Returns null on missing/corrupt data or an unavailable storage. */
export function loadTranscript(storage?: Storage): WidgetMsg[] | null {
  try {
    const store = storage ?? window.sessionStorage;
    const raw = store.getItem(TRANSCRIPT_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return null;
    const valid = parsed.every(
      (m) =>
        m && typeof m === 'object' && typeof m.id === 'number' && (m.from === 'bot' || m.from === 'user') &&
        // A result the widget can't render would crash it again on every reload.
        (!('result' in m) || isRenderableResult(m.result)) &&
        (!('picks' in m) || (Array.isArray(m.picks) && m.picks.every(isStr))) &&
        (!('page' in m) || isPage(m.page)) &&
        (!('previous' in m) || isStr(m.previous)),
    );
    return valid ? (parsed as WidgetMsg[]) : null;
  } catch {
    return null;
  }
}

/** The key the old homepage "New" tip used. The Professor Paws label reuses it, so anyone
    who closed that tip never sees the label either. */
export const ASK_TIP_KEY = 'home_ask_tip_dismissed';

/** Whether the Professor Paws tip was dismissed; unreadable storage counts as not. */
export function askTipDismissed(storage?: Storage): boolean {
  try {
    return (storage ?? window.localStorage).getItem(ASK_TIP_KEY) === '1';
  } catch {
    return false;
  }
}

/** Dismisses the Professor Paws tip for good. Ask calls it whenever it opens, on any page,
    and the label's × calls it too. Storage failures are ignored. */
export function dismissAskTip(storage?: Storage): void {
  try {
    (storage ?? window.localStorage).setItem(ASK_TIP_KEY, '1');
  } catch {
    /* ignore */
  }
}

/** Whether the "Lost? Ask Professor Paws" label shows beside the chat button: only while
    the chat is closed and the tip hasn't been dismissed. */
export function askLabelVisible(open: boolean, storage?: Storage): boolean {
  return !open && !askTipDismissed(storage);
}

/** Fired on window by clearTranscript, so a mounted widget drops the conversation it shows. */
export const TRANSCRIPT_CLEARED_EVENT = 'ask-transcript-cleared';

/** Forgets the saved transcript (on sign-out) and tells the widget to reset; storage
    failures are ignored. */
export function clearTranscript(storage?: Storage): void {
  try {
    const store = storage ?? window.sessionStorage;
    store.removeItem(TRANSCRIPT_KEY);
  } catch {
    /* ignore */
  }
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(TRANSCRIPT_CLEARED_EVENT));
}

/** Persists the last TRANSCRIPT_MAX messages; storage failures are ignored. */
export function saveTranscript(msgs: WidgetMsg[], storage?: Storage): void {
  try {
    const store = storage ?? window.sessionStorage;
    store.setItem(TRANSCRIPT_KEY, JSON.stringify(msgs.slice(-TRANSCRIPT_MAX)));
  } catch {
    /* ignore */
  }
}

/** A /api/chat JSON body the widget can't render (the {"error": ...} bodies of a 429 or a
    500, or a mode missing its fields) becomes an error reply, so the widget never shows an
    empty bubble or crashes. */
export function chatBodyOrError(body: unknown): ChatResponse {
  if (isRenderableResult(body)) return body;
  const error = body && typeof body === 'object' ? (body as { error?: unknown }).error : undefined;
  return { mode: 'error', message: typeof error === 'string' && error ? error : 'Something went wrong — try again.' };
}

/** Replaces the ambiguous name in the question with the picked full name (whole-word,
    case-insensitive); falls back to prefixing the pick when the name is not found. */
export function withName(question: string, ambiguous: string | undefined, pick: string): string {
  if (ambiguous) {
    const escaped = ambiguous.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    let re: RegExp | null = null;
    try {
      re = new RegExp(`(?<![\\w])${escaped}(?![\\w])`, 'i');
    } catch {
      // Old Safari has no lookbehind and throws here; the prefix form still works.
    }
    if (re && re.test(question)) return question.replace(re, () => pick);
  }
  return `${pick}: ${question}`;
}

/** "Showing results for Stavros Tripakis (you typed “Stavros Tripaski”)." for an answer whose
    names Ask matched to the closest professor or course; null when every name matched as typed. */
export function correctionNote(entities: readonly { name?: string; corrected_from?: string }[] | undefined): string | null {
  // A transcript restored from sessionStorage isn't checked past its answer: anything here.
  if (!Array.isArray(entities)) return null;
  const fixed = entities.filter(
    (e) => isStr(e?.name) && isStr(e?.corrected_from) && e.corrected_from.trim()
      && e.corrected_from.trim().toLowerCase() !== e.name.trim().toLowerCase());
  if (!fixed.length) return null;
  return 'Showing results for ' + fixed.map((e) => `${e.name} (you typed “${e.corrected_from!.trim()}”)`).join(' and ') + '.';
}

// Citations in answer text: a run of markers ("[1][4]", "[1] [4]", "[1, 4]") becomes one
// part, so the answer can show it as small superscript links instead of raw brackets. The
// space before a run is dropped ("nice [1]" -> "nice" + cites). CITE_SHOWN is how many
// numbers a run shows before "+N".
export const CITE_SHOWN = 2;
export type CitePart = { text: string } | { cites: number[] };

export function citationParts(text: string): CitePart[] {
  const run = /\s*((?:\[\d+(?:\s*,\s*\d+)*\]\s*)+)/g;
  const parts: CitePart[] = [];
  let last = 0;
  for (let m = run.exec(text); m; m = run.exec(text)) {
    if (m.index > last) parts.push({ text: text.slice(last, m.index) });
    const cites = [...m[1].matchAll(/\d+/g)].map((d) => Number(d[0]));
    parts.push({ cites: [...new Set(cites)] });
    // Keep one space after a run that sits mid-sentence ("[1] and" -> cites + " and").
    last = m.index + m[0].length;
    if (/\s$/.test(m[0]) && last < text.length && !/^[.,;:!?)]/.test(text.slice(last))) {
      parts.push({ text: ' ' });
    }
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}

/** The id of a cited quote's list item: AskSourceItem sets it, a citation link jumps to it.
    askedAt keeps two answers in one transcript apart. */
export const quoteId = (askedAt: number, n: number) => `ask-quote-${askedAt}-${n}`;

/** Text without its [N] markers: the one-line verdict reads at a glance, and the rows under
    it carry the citations. */
export function stripCites(text: string): string {
  return text.replace(/\s*(?:\[\d+(?:\s*,\s*\d+)*\]\s*)+/g, ' ').replace(/\s+([.,;:!?])/g, '$1').trim();
}

/** "From 4 RateMyProfessor reviews and 2 Reddit posts", for the quotes an answer cites. */
export function basisLine(sources: { source?: string | null }[]): string {
  const rmp = sources.filter((s) => s.source === 'rmp').length;
  const reddit = sources.length - rmp;
  const parts = [
    rmp ? `${rmp} RateMyProfessor ${rmp === 1 ? 'review' : 'reviews'}` : '',
    reddit ? `${reddit} Reddit ${reddit === 1 ? 'post' : 'posts'}` : '',
  ].filter(Boolean);
  return parts.length ? `From ${parts.join(' and ')}` : '';
}

/** How recent the cited quotes are: "2021–25", "2024", or "" when no year is known. */
export function yearSpan(sources: { year?: number | null }[]): string {
  const ys = sources.map((s) => s.year).filter((y): y is number => typeof y === 'number' && y > 1990);
  if (!ys.length) return '';
  const lo = Math.min(...ys), hi = Math.max(...ys);
  return lo === hi ? String(lo) : `${lo}–${String(hi).slice(2)}`;
}

/** How many different quotes a row cites: a split opinion's "4 reviews". */
export function citeCount(text: string): number {
  return new Set([...text.matchAll(/\[(\d+)\]/g)].map((m) => m[1])).size;
}
