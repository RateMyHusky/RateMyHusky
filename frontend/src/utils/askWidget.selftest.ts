// Runnable self-check for askWidget helpers (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/askWidget.selftest.ts
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';
import { correctionNote, withName, loadTranscript, saveTranscript, clearTranscript, chatBodyOrError, isRenderableResult, groupOptions, usesDropdowns, matchOptions, nextPicks, askPage, previousQuestion, FOLLOW_UP_MS, askLabelVisible, usableCards, ratingParts, askTipDismissed, dismissAskTip, ASK_TIP_KEY, CHIP_LIMIT, TRANSCRIPT_KEY, TRANSCRIPT_MAX, askedOnPage, askedHere, resendOptions, pageSuggestions, answerTarget, nextSuggestions, citationParts, stripCites, basisLine, yearSpan, citeCount } from './askWidget';
import type { WidgetMsg } from './askWidget';
import type { AskCard } from '../api/api';

function fakeStorage(init: Record<string, string>): Storage {
  const m = new Map(Object.entries(init));
  return {
    get length() { return m.size; },
    clear: () => m.clear(),
    getItem: (k: string) => (m.has(k) ? m.get(k)! : null),
    key: (i: number) => Array.from(m.keys())[i] ?? null,
    removeItem: (k: string) => { m.delete(k); },
    setItem: (k: string, v: string) => { m.set(k, String(v)); },
  };
}

function throwingStorage(): Storage {
  const boom = () => { throw new Error('storage unavailable'); };
  return { length: 0, clear: boom, getItem: boom, key: boom, removeItem: boom, setItem: boom };
}

function msgs(n: number): WidgetMsg[] {
  return Array.from({ length: n }, (_, i) => ({ id: i, from: i % 2 ? 'bot' : 'user', text: `m${i}` }) as WidgetMsg);
}

function selftest(): number {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };

  check('correctionNote names the match and what was typed',
    correctionNote([{ name: 'Stavros Tripakis', corrected_from: 'Stavros Tripaski' }])
      === 'Showing results for Stavros Tripakis (you typed “Stavros Tripaski”).');
  check('correctionNote joins two corrections',
    correctionNote([{ name: 'Kyle Wholey', corrected_from: 'Whooley' }, { name: 'CS3000', corrected_from: 'Algorithms and Datta' }])
      === 'Showing results for Kyle Wholey (you typed “Whooley”) and CS3000 (you typed “Algorithms and Datta”).');
  check('correctionNote skips names typed right', correctionNote([{ name: 'John Rachlin' }]) === null);
  check('correctionNote skips a case-only difference', correctionNote([{ name: 'John Rachlin', corrected_from: 'john rachlin' }]) === null);
  check('correctionNote handles no entities', correctionNote(undefined) === null && correctionNote([]) === null);
  check('correctionNote ignores entities that are not a list (a stored transcript)',
    correctionNote({} as never) === null && correctionNote('x' as never) === null);
  check('withName swaps a surname', withName('is lee hard?', 'Lee', 'Wei Lee') === 'is Wei Lee hard?');
  check('withName escapes metacharacters', withName("is O'Brien.? fair", "O'Brien.?", "Ann O'Brien") === "is Ann O'Brien fair");
  check('withName handles a dotted name', withName('is st. john hard', 'St. John', 'Mary St. John') === 'is Mary St. John hard');
  check('withName falls back when absent', withName('is he hard', 'Lee', 'Wei Lee') === 'Wei Lee: is he hard');
  check('withName falls back without ambiguous', withName('x', undefined, 'CS2500') === 'CS2500: x');
  check('withName does not match inside a longer word', withName('is leeway ok', 'Lee', 'Wei Lee') === 'Wei Lee: is leeway ok');
  check('withName treats $ in pick literally', withName('is lee hard', 'Lee', "A$&B") === 'is A$&B hard');

  check('load: missing key -> null', loadTranscript(fakeStorage({})) === null);
  check('load: bad JSON -> null', loadTranscript(fakeStorage({ ask_widget_v1: '{oops' })) === null);
  check('load: old shape -> null', loadTranscript(fakeStorage({ ask_widget_v1: '{"query":"x"}' })) === null);
  check('load: bad element -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot"},{"id":"2","from":"user"}]' })) === null);
  check('load: bad from -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"system"}]' })) === null);
  check('load: throwing storage -> null', loadTranscript(throwingStorage()) === null);
  check('save/load round trip', (() => { const s = fakeStorage({}); saveTranscript(msgs(3), s); const r = loadTranscript(s); return !!r && r.length === 3 && r[2].text === 'm2'; })());
  check('save keeps last 30', (() => { const s = fakeStorage({}); saveTranscript(msgs(40), s); const r = loadTranscript(s)!; return r.length === TRANSCRIPT_MAX && r[0].id === 10; })());
  check('save on throwing storage does not throw', (() => { saveTranscript(msgs(1), throwingStorage()); return true; })());
  check('default storage absent (node) does not throw', (() => { saveTranscript(msgs(1)); return loadTranscript() === null; })());

  // A saved result the widget can't render must not be replayed into it after a reload.
  check('load: result with a mode -> kept', (() => { const r = loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":{"mode":"error","message":"x"}}]' })); return !!r && r.length === 1; })());
  check('load: result without a mode -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":{"error":"x"}}]' })) === null);
  check('load: result with a non-string mode -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":{"mode":3}}]' })) === null);
  check('load: result that is not an object -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":"answer"}]' })) === null);
  check('load: null result -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":null}]' })) === null);

  check('clearTranscript removes the saved transcript', (() => { const s = fakeStorage({}); saveTranscript(msgs(2), s); clearTranscript(s); return s.getItem(TRANSCRIPT_KEY) === null; })());
  check('clearTranscript on throwing storage does not throw', (() => { clearTranscript(throwingStorage()); return true; })());
  check('clearTranscript with no default storage (node) does not throw', (() => { clearTranscript(); return true; })());

  // 429 and 500 bodies are {"error": ...}: they must become an error bubble, never an empty one.
  const fallback = 'Something went wrong — try again.';
  const asErr = (b: unknown, msg: string) => { const r = chatBodyOrError(b); return r.mode === 'error' && r.message === msg; };
  check('chatBody: {error} -> error with its message', asErr({ error: 'Internal server error' }, 'Internal server error'));
  check('chatBody: {} -> error with the fallback', asErr({}, fallback));
  check('chatBody: non-string error -> fallback', asErr({ error: 42 }, fallback));
  check('chatBody: null -> fallback', asErr(null, fallback));
  check('chatBody: array -> fallback', asErr([], fallback));
  check('chatBody: non-string mode -> fallback', asErr({ mode: 7 }, fallback));
  check('chatBody: a body with a mode passes through', (() => { const b = { mode: 'error', message: 'Sign in to use Ask mode.' }; return chatBodyOrError(b) === b; })());
  // A mode missing the fields AskAnswer reads would crash the widget: it becomes an error.
  check('chatBody: question with no answer -> fallback', asErr({ mode: 'question', results: [] }, fallback));
  check('chatBody: disambiguation with no matches -> fallback', asErr({ mode: 'disambiguation', message: 'x' }, fallback));

  // Per-mode shapes, as AskAnswer reads them.
  check('renderable: answered question', isRenderableResult({ mode: 'question', answer: 'a [1]', sources: [{ source_id: 1 }], cited: [1], course_code: null }));
  check('renderable: keyword fallback needs only a mode', isRenderableResult({ mode: 'keyword' }));
  check('renderable: unknown mode needs only a mode', isRenderableResult({ mode: 'something_new' }));
  check('renderable: site_help with links and menu', isRenderableResult({ mode: 'site_help', answer: 'x', links: [{ label: 'FAQ', href: '/faq' }], menu: [{ id: 'a', title: 'A' }] }));
  check('not renderable: site_help without links', !isRenderableResult({ mode: 'site_help', answer: 'x' }));
  check('not renderable: site_help_choice without options', !isRenderableResult({ mode: 'site_help_choice', message: 'x' }));
  check('not renderable: course_list with a codeless course', !isRenderableResult({ mode: 'course_list', answer: 'x', courses: [{ name: 'n' }] }));
  check('not renderable: course_list with a string rating', !isRenderableResult({ mode: 'course_list', answer: 'x', courses: [{ code: 'CS1', rating: '4' }] }));
  check('renderable: course_teachers with rated professors', isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', teachers: [{ name: 'A', slug: 'a', rating: 4.2, difficulty: null, last_reviewed: '2025-04-01' }] }));
  check('renderable: course_teachers with no professors', isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', teachers: [] }));
  check('not renderable: course_teachers without a course code', !isRenderableResult({ mode: 'course_teachers', message: 'x', teachers: [] }));
  check('renderable: course_teachers marking next term', isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', upcoming_term: 'Spring 2027', teachers: [{ name: 'A', rating: 4.2, teaching_next: true }] }));
  check('not renderable: course_teachers with a string teaching_next', !isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', teachers: [{ name: 'A', rating: 4.2, teaching_next: 'yes' }] }));
  check('not renderable: course_teachers with a numeric upcoming_term', !isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', upcoming_term: 2027, teachers: [] }));
  check('not renderable: course_teachers with a string rating', !isRenderableResult({ mode: 'course_teachers', message: 'x', course_code: 'CS3500', teachers: [{ name: 'A', rating: '4' }] }));
  check('not renderable: error without a message', !isRenderableResult({ mode: 'error' }));
  check('load: a saved disambiguation without matches -> null',
    loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","result":{"mode":"disambiguation","message":"x"}}]' })) === null);

  check('renderable: site_help menu with groups', isRenderableResult({ mode: 'site_help', answer: 'x', links: [], menu: [{ id: 'a', title: 'A', group: 'G' }] }));
  check('not renderable: site_help menu with a non-string group', !isRenderableResult({ mode: 'site_help', answer: 'x', links: [], menu: [{ id: 'a', title: 'A', group: 3 }] }));

  // Long option lists become one dropdown per group, in the order the groups first appear.
  const opts = (n: number, group?: (i: number) => string) =>
    Array.from({ length: n }, (_, i) => ({ id: `t${i}`, title: `T${i}`, ...(group ? { group: group(i) } : {}) }));
  check('dropdowns: at the chip limit stays chips', !usesDropdowns(opts(CHIP_LIMIT)));
  check('dropdowns: one over the limit switches', usesDropdowns(opts(CHIP_LIMIT + 1)));
  check('dropdowns: no options stays chips', !usesDropdowns([]));
  check('groupOptions keeps first-seen group order', (() => {
    const g = groupOptions(opts(5, (i) => (i % 2 ? 'B' : 'A')), 'All');
    return g.map((x) => x.label).join() === 'A,B' && g[0].options.map((o) => o.id).join() === 't0,t2,t4'
      && g[1].options.map((o) => o.id).join() === 't1,t3';
  })());
  check('groupOptions puts ungrouped options under the fallback', (() => {
    const g = groupOptions(opts(3), 'All topics');
    return g.length === 1 && g[0].label === 'All topics' && g[0].options.length === 3;
  })());
  check('groupOptions: an empty group name uses the fallback', groupOptions([{ id: 'a', title: 'A', group: '' }], 'All')[0].label === 'All');

  // Professors who share a name: each button says which one, and ids stay unique.
  const twoWeis = [
    { name: 'Wei Li', department: 'Biology', pick: 'Wei Li', slug: 'wei-li', detail: 'Biology' },
    { name: 'Wei Li', department: 'Khoury', pick: 'Wei Li', slug: 'wei-li-2', detail: 'Khoury' },
  ];
  check('matchOptions labels same-name professors with their detail', (() => {
    const o = matchOptions(twoWeis);
    return o[0].title === 'Wei Li (Biology)' && o[1].title === 'Wei Li (Khoury)' && o[0].id !== o[1].id;
  })());
  check('matchOptions keys on the slug when there is one', matchOptions(twoWeis).map((o) => o.id).join() === 'wei-li,wei-li-2');
  check('matchOptions falls back to pick, then name', (() => {
    const o = matchOptions([{ name: 'CS2500 Fundies', department: '', pick: 'CS2500' }, { name: 'Ann Lee', department: 'Khoury' }]);
    return o[0].id === 'CS2500' && o[0].title === 'CS2500 Fundies' && o[1].id === 'Ann Lee' && o[1].title === 'Ann Lee';
  })());
  check('renderable: disambiguation with slug and detail', isRenderableResult({ mode: 'disambiguation', message: 'x', matches: twoWeis }));
  check('not renderable: disambiguation with a non-string slug', !isRenderableResult({ mode: 'disambiguation', message: 'x', matches: [{ name: 'A', slug: 3 }] }));

  // Picks carried with a re-asked question: earlier ones stay, so a question naming two
  // same-name professors can pin both; at most two, newest kept.
  check('nextPicks adds the new pick', nextPicks(undefined, 'wei-li-2').join() === 'wei-li-2');
  check('nextPicks keeps an earlier pick', nextPicks(['wei-li-2'], 'bo-chen').join() === 'wei-li-2,bo-chen');
  check('nextPicks keeps the newest two', nextPicks(['a', 'b'], 'c').join() === 'b,c');
  check('nextPicks without a new slug keeps the old ones', nextPicks(['a'], undefined).join() === 'a');
  check('nextPicks does not repeat a slug', nextPicks(['a'], 'a').join() === 'a');

  // askPage: the professor or course page a question is asked on.
  check('askPage reads a professor page', JSON.stringify(askPage('/professors/john-rachlin')) === '{"professor":"john-rachlin"}');
  check('askPage reads a course page with a trailing slash', JSON.stringify(askPage('/courses/CS3500/')) === '{"course":"CS3500"}');
  check('askPage decodes the address', JSON.stringify(askPage('/courses/CS%203500')) === '{"course":"CS 3500"}');
  check('askPage ignores the catalog pages', askPage('/professors') === undefined && askPage('/courses') === undefined);
  check('askPage ignores deeper and other pages', askPage('/professors/a/b') === undefined && askPage('/rate') === undefined);
  check('askPage ignores a malformed address', askPage('/professors/%E0%A4%A') === undefined);

  // previousQuestion: what a follow-up builds on.
  {
    const now = 1_000_000_000;
    const answer = (extra: Partial<WidgetMsg> = {}, result: Record<string, unknown> = {}): WidgetMsg => ({
      id: 2, from: 'bot', status: 200, askedAt: now - 60_000, question: 'is John Rachlin good?',
      result: { mode: 'question', answer: 'Yes.', sources: [], professor_slug: null, course_code: null, disclaimer: '', ...result } as WidgetMsg['result'],
      ...extra,
    });
    const user: WidgetMsg = { id: 1, from: 'user', text: 'is John Rachlin good?' };
    check('previousQuestion: the question just answered', previousQuestion([user, answer()], now) === 'is John Rachlin good?');
    check('previousQuestion: prefers asked_as, so a chain keeps its context',
      previousQuestion([user, answer({}, { asked_as: 'is John Rachlin good? Follow-up: does he curve?' })], now)
        === 'is John Rachlin good? Follow-up: does he curve?');
    check('previousQuestion: a course_teachers answer counts',
      previousQuestion([answer({}, { mode: 'course_teachers', message: '', course_code: 'CS3500', teachers: [] })], now) === 'is John Rachlin good?');
    check('previousQuestion: none after a refusal', previousQuestion([answer({}, { mode: 'out_of_scope', comments: [], professors: [] })], now) === undefined);
    check('previousQuestion: none after an error status', previousQuestion([answer({ status: 401 })], now) === undefined);
    check('previousQuestion: none once the answer is old', previousQuestion([answer({ askedAt: now - FOLLOW_UP_MS - 1 })], now) === undefined);
    check('previousQuestion: only the latest reply counts',
      previousQuestion([answer(), user, answer({ id: 4 }, { mode: 'disambiguation', message: '', matches: [] })], now) === undefined);
    check('previousQuestion: none in an empty transcript', previousQuestion([], now) === undefined);
    const rachlin = { professor: 'john-rachlin' };
    check('previousQuestion: same page counts',
      previousQuestion([answer({ page: rachlin })], now, { professor: 'john-rachlin' }) === 'is John Rachlin good?');
    check('previousQuestion: none from another page',
      previousQuestion([answer({ page: rachlin })], now, { course: 'CS3500' }) === undefined);
    check('previousQuestion: none from off any page once on one', previousQuestion([answer()], now, rachlin) === undefined);
    check('previousQuestion: none from a page once off it', previousQuestion([answer({ page: rachlin })], now) === undefined);
    check('suggestions: none off a page', pageSuggestions(undefined).length === 0);
    check('suggestions: a professor page names no one', pageSuggestions(rachlin).every(q => !/rachlin/i.test(q)) && pageSuggestions(rachlin).length === 3);
    check('suggestions: a course page asks who is best', pageSuggestions({ course: 'CS3500' })[0].includes('best professor'));
    check('askedOnPage: a reply on this page', askedOnPage([answer({ page: rachlin })], { professor: 'john-rachlin' }));
    check('askedOnPage: not for another page', !askedOnPage([answer({ page: rachlin })], { course: 'CS3500' }));
    check('askedOnPage: a reply off any page is not this page', !askedOnPage([answer()], rachlin));
    // Third review on #308: a resend keeps the follow-up, and suggestions de-dupe per page.
    check('resendOptions: keeps page and previous, skips help',
      JSON.stringify(resendOptions({ ...answer({ page: rachlin }), previous: 'is John Rachlin good?' }))
        === JSON.stringify({ skipHelp: true, page: rachlin, previous: 'is John Rachlin good?' }));
    check('resendOptions: nothing extra off a page with no previous',
      JSON.stringify(resendOptions(answer())) === JSON.stringify({ skipHelp: true }));
    check('askedHere: only questions answered on this page',
      JSON.stringify(askedHere([answer({ page: rachlin }), answer({ id: 5, question: 'how are the exams?' })], { course: 'CS3500' })) === '[]');
    check('askedHere: off any page counts off any page',
      JSON.stringify(askedHere([answer({ question: 'how are the exams?' })], undefined)) === '["how are the exams?"]');
    // answerTarget: what the chips after an answer follow up on
    check('answerTarget: a professor answer', JSON.stringify(answerTarget(answer({}, { professor_slug: 'john-rachlin' }), now)) === '{"professor":"john-rachlin"}');
    check('answerTarget: a course answer', JSON.stringify(answerTarget(answer({}, { course_code: 'CS3500' }), now)) === '{"course":"CS3500"}');
    check('answerTarget: a teachers list is its course', JSON.stringify(answerTarget(answer({}, { mode: 'course_teachers', message: '', course_code: 'CS3800', teachers: [] }), now)) === '{"course":"CS3800"}');
    check('answerTarget: none for two subjects', answerTarget(answer({}, { professor_slug: 'a', entities: [{ name: 'A' }, { name: 'B' }] }), now) === undefined);
    check('answerTarget: none once old', answerTarget(answer({ askedAt: now - FOLLOW_UP_MS - 1 }, { professor_slug: 'a' }), now) === undefined);
    check('answerTarget: none for an error', answerTarget(answer({ status: 401 }, { professor_slug: 'a' }), now) === undefined);
    check('answerTarget: none for a user message', answerTarget(user, now) === undefined);
    // nextSuggestions: leave out what was asked
    const all = ['How are the exams?', 'Is the workload heavy?', 'Are the lectures clear?', 'Is the grading fair?'];
    check('nextSuggestions: three by default', nextSuggestions(all, []).length === 3);
    check('nextSuggestions: drops an asked topic', !nextSuggestions(all, ['what are rachlin exams like']).includes('How are the exams?'));
    check('nextSuggestions: drops the same question', !nextSuggestions(all, ['is the workload heavy?']).includes('Is the workload heavy?'));
    check('nextSuggestions: after a teachers list, easiest comes first and best goes',
      (() => { const n = nextSuggestions(['Who is the best professor for this course?', ...all], ['best prof for CS3800'], true); return n[0] === 'Who is the easiest professor for this course?' && !n.some(q => q.includes('best')); })());
    check('nextSuggestions: no easiest twice', !nextSuggestions(all, ['easiest prof for CS3800'], true).some(q => q.includes('easiest')));
  }
  check('load: a message with picks -> kept', (() => {
    const r = loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","picks":["wei-li-2"]}]' }));
    return !!r && r[0].picks?.[0] === 'wei-li-2';
  })());
  check('load: non-string picks -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","picks":[3]}]' })) === null);
  {
    const r = loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","page":{"course":"CS3500"}}]' }));
    check('load: keeps the page a question was asked on', r?.[0].page !== undefined && 'course' in r[0].page && r[0].page.course === 'CS3500');
  }
  check('load: a malformed page -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","page":{"professor":3}}]' })) === null);
  check('load: a page with extra keys -> null', loadTranscript(fakeStorage({ ask_widget_v1: '[{"id":1,"from":"bot","page":{"professor":"a","course":"b"}}]' })) === null);

  // The tip's dismissal: opening Ask anywhere sets it, and blocked storage never throws.
  check('askTip: not dismissed by default', !askTipDismissed(fakeStorage({})));
  check('askTip: dismiss then read', (() => { const s = fakeStorage({}); dismissAskTip(s); return askTipDismissed(s) && s.getItem(ASK_TIP_KEY) === '1'; })());
  check('askTip: throwing storage reads as not dismissed', !askTipDismissed(throwingStorage()));
  check('askTip: dismiss on throwing storage does not throw', (() => { dismissAskTip(throwingStorage()); return true; })());
  check('askTip: no default storage (node) does not throw', (() => { dismissAskTip(); return !askTipDismissed(); })());
  // The Professor Paws label beside the chat button: shown while the chat is closed, until dismissed.
  check('askLabel: closed and not dismissed -> shown', askLabelVisible(false, fakeStorage({})));
  check('askLabel: open -> hidden', !askLabelVisible(true, fakeStorage({})));
  check('askLabel: dismissed -> hidden', !askLabelVisible(false, fakeStorage({ [ASK_TIP_KEY]: '1' })));
  check('askLabel: throwing storage -> shown, no throw', askLabelVisible(false, throwingStorage()));

  // Answer cards: a bad card falls back to the paragraph; it never drops the message.
  const card = (over: Record<string, unknown> = {}) => ({ kind: 'professor', name: 'Dana Whitfield', says: [{ source: 'rmp', text: 'clear [1]' }], source_ids: [1], ...over });
  check('cards: undefined -> null', usableCards(undefined) === null);
  check('cards: empty list -> kept', usableCards({ summary: 'a', entities: [] })?.summary === 'a');
  check('cards: valid card -> kept', usableCards({ summary: 'a', entities: [card()] })?.entities.length === 1);
  check('cards: nulls in optional fields -> kept', usableCards({ summary: 'a', entities: [card({ department: null, rating: null, course_code: null })] }) !== null);
  check('cards: missing says -> null', usableCards({ summary: 'a', entities: [card({ says: undefined })] }) === null);
  check('cards: unknown source -> null', usableCards({ summary: 'a', entities: [card({ says: [{ source: 'x', text: 't' }] })] }) === null);
  check('cards: string source id -> null', usableCards({ summary: 'a', entities: [card({ source_ids: ['1'] })] }) === null);
  check('cards: non-string course -> null', usableCards({ summary: 'a', entities: [card({ courses: [1] })] }) === null);
  check('cards: bad kind -> null', usableCards({ summary: 'a', entities: [card({ kind: 'dept' })] }) === null);
  check('cards: no summary -> null', usableCards({ entities: [] }) === null);
  check('cards: bad cards still renderable', isRenderableResult({ mode: 'question', answer: 'a', cards: { summary: 1 } }));
  const prof = card({ rating: 3.9, difficulty: 3.6, would_take_again_pct: 71.4, total_reviews: 42 }) as unknown as AskCard;
  check('ratingParts: full professor', ratingParts(prof).join(' | ') === '3.9/5 overall | 3.6/5 difficulty | 71% would take again | 42 ratings');
  check('ratingParts: nothing -> empty', ratingParts(card() as unknown as AskCard).length === 0);
  check('ratingParts: course rating + difficulty', ratingParts(card({ kind: 'course', rating: 3, difficulty: 2.25 }) as unknown as AskCard).join(' | ') === '3.0/5 overall | 2.3/5 difficulty');
  check('ratingParts: one rating', ratingParts(card({ total_reviews: 1 }) as unknown as AskCard).join() === '1 rating');
  check('ratingParts: zero ratings -> no count', ratingParts(card({ total_reviews: 0 }) as unknown as AskCard).length === 0);

  const cp = (t: string) => JSON.stringify(citationParts(t));
  check('citationParts: a run is one part, space before it dropped',
    cp('Yes, students describe him as nice [1][4][7][8] and fair [5].') ===
    JSON.stringify([{ text: 'Yes, students describe him as nice' }, { cites: [1, 4, 7, 8] }, { text: ' ' },
      { text: 'and fair' }, { cites: [5] }, { text: '.' }]));
  check('citationParts: spaced and comma runs', cp('a [1] [2], b [3, 4]') ===
    JSON.stringify([{ text: 'a' }, { cites: [1, 2] }, { text: ', b' }, { cites: [3, 4] }]));
  check('citationParts: repeats collapse', cp('x [2][2]') === JSON.stringify([{ text: 'x' }, { cites: [2] }]));
  check('citationParts: no citations -> one text part', cp('Reviews don\'t say.') === JSON.stringify([{ text: 'Reviews don\'t say.' }]));
  check('citationParts: a bracketed word is text', cp('the [final] exam') === JSON.stringify([{ text: 'the [final] exam' }]));

  check('stripCites: verdict without markers', stripCites('Very hard. Students call it the hardest [1][2][6].') === 'Very hard. Students call it the hardest.');
  check('stripCites: mid-sentence run', stripCites('Yes [1], mostly [2, 3] fair') === 'Yes, mostly fair');
  check('basisLine: both sites', basisLine([{ source: 'rmp' }, { source: 'rmp' }, { source: 'reddit' }]) === 'From 2 RateMyProfessor reviews and 1 Reddit post');
  check('basisLine: none', basisLine([]) === '');
  check('yearSpan: range', yearSpan([{ year: 2021 }, { year: 2025 }, { year: null }]) === '2021–25');
  check('yearSpan: one year / none', yearSpan([{ year: 2024 }]) === '2024' && yearSpan([{}]) === '');
  check('citeCount: distinct', citeCount('a [1][3] b [3][4]') === 3);
  check('cards: points and pick -> kept', usableCards({ summary: 'a', entities: [card({ points: [{ kind: 'point', label: 'Lectures', text: 'Clear [1]' }], pick: true })] }) !== null);
  check('cards: bad point -> dropped', usableCards({ summary: 'a', entities: [card({ points: [{ kind: 'note', label: 'x', text: 'y' }] })] }) === null);

  // Old Safari has no lookbehind: building the RegExp throws there, and the pick is prefixed.
  check('withName falls back when RegExp construction throws', (() => {
    const RealRegExp = globalThis.RegExp;
    globalThis.RegExp = function () { throw new SyntaxError('Invalid regular expression: invalid group specifier name'); } as unknown as RegExpConstructor;
    try {
      return withName('is lee hard?', 'Lee', 'Wei Lee') === 'Wei Lee: is lee hard?';
    } finally {
      globalThis.RegExp = RealRegExp;
    }
  })());

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  process.exit(selftest());
}
