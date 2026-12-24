import { useState, useRef, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { askChat, askHelp, askSuggestions } from '../api/api';
import { answerTarget, askedHere, askedOnPage, askLabelVisible, askPage, dismissAskTip, nextSuggestions, pageSuggestions, previousQuestionNow, resendOptions, samePage, usableCards, loadTranscript, nextPicks, saveTranscript, usesDropdowns, withName, TRANSCRIPT_CLEARED_EVENT } from '../utils/askWidget';
import type { WidgetMsg } from '../utils/askWidget';
import type { AskPage, ChatResponse } from '../api/api';
import AskAnswer from './AskAnswer';
import type { AskPick } from './AskAnswer';
import './AskWidget.css';

const GREETING: WidgetMsg = {
  id: 0,
  from: 'bot',
  text: "Hi — I'm Professor Paws, RateMyHusky's assistant. Ask how the site works, or about one professor or course at a time.",
};

const SIGN_IN_TEXT = 'Sign in with your Husky account to ask about professors and courses.';

// A reply whose follow-ups render as dropdowns gets the full panel width (see AskMenu).
const hasDropdowns = (r?: ChatResponse) =>
  (r?.mode === 'site_help' && !!r.menu && usesDropdowns(r.menu))
  || (r?.mode === 'disambiguation' && usesDropdowns(r.matches))
  // Answer cards are laid out in rows, so they get the full width too.
  || (r?.mode === 'question' && !!usableCards(r.cards));

/* Entry point for the site assistant. Open/close is driven entirely by the
   `open` class — see AskWidget.css for the animation.

   The container is a div, not a button, so the controls and the chat form can
   be real interactive elements nested inside it.

   Answers come from /api/chat (askChat / askHelp). Signed-out users get site
   help; anything else 401s and shows a sign-in prompt. */
const AskWidget = () => {
  const [open, setOpen] = useState(false);
  // Held in state too, so the label stays hidden for the page view when storage is blocked.
  const [labelShown, setLabelShown] = useState(() => askLabelVisible(false));
  // When the panel last opened or sent: what "fresh" means for an answer's follow-up chips.
  const [renderNow, setRenderNow] = useState(() => Date.now());
  const openChat = () => { setOpen(true); setLabelShown(false); setRenderNow(Date.now()); };
  const [messages, setMessages] = useState<WidgetMsg[]>(() => loadTranscript() ?? [GREETING]);
  const [draft, setDraft] = useState('');
  const [pending, setPending] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const openBtnRef = useRef<HTMLButtonElement>(null);
  const seq = useRef(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    saveTranscript(messages);
  }, [messages]);

  // Sign-out clears the saved transcript; drop the one on screen too, along with any
  // answer still on its way, so the next message can't save the old conversation back.
  useEffect(() => {
    const reset = () => {
      seq.current += 1;
      setMessages([GREETING]);
      setPending(false);
      setDraft('');
    };
    window.addEventListener(TRANSCRIPT_CLEARED_EVENT, reset);
    return () => window.removeEventListener(TRANSCRIPT_CLEARED_EVENT, reset);
  }, []);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, open, pending]);

  useEffect(() => {
    if (!open) return;
    dismissAskTip();
  }, [open]);

  /* The software keyboard shrinks the visual viewport but not the layout one,
     so a position:fixed panel does not move and the keyboard lands on top of
     the input. Publish the covered height as --ask-kb; the CSS lifts and
     clamps the panel by it. On Android configs that resize the layout viewport
     instead, this measures 0 and dvh already handles it. */
  useEffect(() => {
    const vv = window.visualViewport;
    const root = document.documentElement;
    const clear = () => root.style.setProperty('--ask-kb', '0px');

    if (!vv || !open) {
      clear();
      return;
    }

    const sync = () => {
      const covered = window.innerHeight - vv.height - vv.offsetTop;
      root.style.setProperty('--ask-kb', `${Math.max(0, Math.round(covered))}px`);
    };

    sync();
    vv.addEventListener('resize', sync);
    vv.addEventListener('scroll', sync);
    return () => {
      vv.removeEventListener('resize', sync);
      vv.removeEventListener('scroll', sync);
      clear();
    };
  }, [open]);

  const nextId = (m: WidgetMsg[]) => (m.length ? m[m.length - 1].id + 1 : 0);

  // Appends the user bubble, runs the request, then appends the bot answer. A newer
  // request (or unmount) makes this one's answer stale and it is dropped.
  const ask = async (shown: string, request: () => ReturnType<typeof askChat>, question: string, picks?: string[],
                     page?: AskPage, previous?: string) => {
    setMessages(m => [...m, { id: nextId(m), from: 'user', text: shown }]);
    setPending(true);
    const reqId = ++seq.current;
    const { status, body } = await request();
    if (reqId !== seq.current || !mounted.current) return;
    setRenderNow(() => Date.now());
    setMessages(m => [...m, {
      id: nextId(m), from: 'bot', result: body, status, askedAt: Date.now(), question,
      ...(picks?.length ? { picks } : {}),
      ...(page ? { page } : {}),
      ...(previous ? { previous } : {}),
    }]);
    setPending(false);
  };

  // A question asked on a professor or course page is about it when it names no one, and a
  // follow-up ("does he curve?") builds on the question just answered.
  const { pathname } = useLocation();
  // A suggestion chip is an Ask question by construction, so it skips site help: "Who is the
  // best professor for this course?" otherwise matched the GOATED Professors topic ("best").
  const send = (text: string, { skipHelp = false } = {}) => {
    const page = askPage(pathname);
    const previous = previousQuestionNow(messages, page);
    return ask(text, () => askChat(text, { skipHelp, page, previous }), text, undefined, page, previous);
  };
  // Suggested questions, from what each professor's or course's reviews talk about (fetched
  // once per target while the panel is open; the defaults stand in until then or on failure).
  const [fetched, setFetched] = useState<Record<string, string[]>>({});
  const requested = useRef(new Set<string>());
  const currentPage = askPage(pathname);
  const asked = askedHere(messages, currentPage);
  // Taps for a professor or course page, until something is asked there.
  const pageQs = askedOnPage(messages, currentPage) || !currentPage
    ? []
    : nextSuggestions(fetched[JSON.stringify(currentPage)] ?? pageSuggestions(currentPage), asked);
  // After an answer about one professor or course, asked on this page (or off any page), the
  // likely next questions: tapped, each follows up on it (previousQuestion).
  const last = messages[messages.length - 1];
  const lastTarget = last && !pending && samePage(last.page, currentPage) ? answerTarget(last, renderNow) : undefined;
  const nextQs = lastTarget
    ? nextSuggestions(fetched[JSON.stringify(lastTarget)] ?? pageSuggestions(lastTarget), asked,
                      last.result?.mode === 'course_teachers')
    : [];
  useEffect(() => {
    if (!open) return;
    for (const target of [pageQs.length ? currentPage : undefined, lastTarget]) {
      if (!target) continue;
      const key = JSON.stringify(target);
      if (requested.current.has(key)) continue;
      requested.current.add(key);
      void askSuggestions(target).then(qs => {
        if (mounted.current && qs.length) setFetched(f => ({ ...f, [key]: qs }));
      });
    }
  });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    // The server answers a one-character question with an empty result: don't send it.
    if (text.length < 2 || pending) return;
    setDraft('');
    void send(text);
  };

  const onPick = (msg: WidgetMsg, pick: AskPick) => {
    if (pending) return;
    if (pick.kind === 'other') {
      const question = msg.question ?? '';
      void ask('No, other', () => askChat(question, resendOptions(msg)), question, undefined, msg.page, msg.previous);
      return;
    }
    if (pick.kind === 'help') {
      const r = msg.result;
      const topics = r?.mode === 'site_help' ? r.menu : r?.mode === 'site_help_choice' ? r.options : undefined;
      const title = topics?.find(i => i.id === pick.id)?.title ?? 'How does this site work?';
      void ask(title, () => askHelp(pick.id), title);
      return;
    }
    const ambiguous = msg.result?.mode === 'disambiguation' ? msg.result.ambiguous : undefined;
    // A disambiguation reply means the question already went past site help: keep it there,
    // or a keyword in it ("Lee vs Guha") brings the site-help prompt back.
    const text = withName(msg.question ?? '', ambiguous, pick.pick);
    // The slug pins the professor, so a pick between two with the same name works. Earlier
    // picks for this question go too, or a second ambiguous name would undo the first pick.
    const picks = nextPicks(msg.picks, pick.slug);
    void ask(text, () => askChat(text, { ...resendOptions(msg), picks }), text, picks, msg.page, msg.previous);
  };

  const renderBot = (m: WidgetMsg) => {
    if (m.status === 401) {
      return (
        <>
          <p className="ask-answer">{SIGN_IN_TEXT}</p>
          <div className="ask-chips">
            <button
              type="button"
              className="ask-chip"
              onClick={() => window.dispatchEvent(new CustomEvent('open-signin'))}
            >
              Sign in
            </button>
            <button type="button" className="ask-chip" onClick={() => onPick(m, { kind: 'help', id: 'menu' })}>
              How does this site work?
            </button>
          </div>
        </>
      );
    }
    if (m.result) {
      return (
        <>
          {m.result.warning && <p className="ask-answer ask-warning">{m.result.warning}</p>}
          <AskAnswer result={m.result} askedAt={m.askedAt ?? 0} onPick={p => onPick(m, p)} />
        </>
      );
    }
    return m.text;
  };

  return (
    <>
    {/* A sibling of the widget, not a child: the widget's box clips anything outside it. */}
    {labelShown && !open && (
      <div className="ask-label" role="group" aria-label="Professor Paws tip">
        {/* A mouse shortcut for the chat button beside it, which is the accessible control.
            preventDefault on mousedown keeps focus off it, since it's hidden from screen readers. */}
        <button
          className="ask-label-open"
          onMouseDown={e => e.preventDefault()}
          onClick={openChat}
          tabIndex={-1}
          aria-hidden
        >
          <span className="ask-label-lost">Lost? </span>Ask Professor Paws
        </button>
        <button
          className="ask-label-close"
          onClick={() => {
            dismissAskTip();
            setLabelShown(false);
            // The × is about to unmount; hand focus to the chat button so a keyboard user
            // keeps their place instead of starting over from the top of the page.
            openBtnRef.current?.focus();
          }}
          aria-label="Hide the Professor Paws tip"
        >
          ×
        </button>
      </div>
    )}
    <div
      className={`ask-widget ${open ? 'open' : ''}`}
      // The box never scrolls (overflow: clip); this undoes it where clip isn't supported.
      onScroll={e => { e.currentTarget.scrollTop = 0; e.currentTarget.scrollLeft = 0; }}
    >
      <button
        ref={openBtnRef}
        className="ask-widget-open"
        onClick={openChat}
        aria-label="Ask Professor Paws"
        aria-expanded={open}
        aria-hidden={open}
        tabIndex={open ? -1 : 0}
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
        </svg>
      </button>

      {/* inert while closed: links and chips in the hidden log stay out of the tab order. */}
      <div className="ask-panel" aria-hidden={!open} inert={!open}>
        <header className="ask-panel-head">
          <img className="ask-panel-logo" src="/logo-mascot.png" alt="" width={28} height={28} />
          <span className="ask-panel-title">Professor Paws</span>
        </header>

        <div className="ask-panel-log" ref={logRef}>
          {messages.map(m =>
            m.from === 'user' ? (
              <p key={m.id} className="ask-msg ask-msg-user">{m.text}</p>
            ) : (
              <div key={m.id} className={`ask-msg ask-msg-bot${hasDropdowns(m.result) ? ' ask-msg-wide' : ''}`}>
                {renderBot(m)}
              </div>
            ),
          )}
          {!pending && (pageQs.length > 0 || nextQs.length > 0) && (
            <div className="ask-msg ask-msg-bot">
              <p className="ask-answer">
                {nextQs.length > 0 ? 'Ask next:' : `Ask about this ${currentPage && 'course' in currentPage ? 'course' : 'professor'}:`}
              </p>
              <div className="ask-chips">
                {(nextQs.length > 0 ? nextQs : pageQs).map(text => (
                  <button key={text} type="button" className="ask-chip" onClick={() => void send(text, { skipHelp: true })}>
                    {text}
                  </button>
                ))}
              </div>
            </div>
          )}
          {pending && (
            <div className="ask-msg ask-msg-bot ask-typing" role="status" aria-label="Thinking">
              <span /><span /><span />
            </div>
          )}
        </div>

        <form className="ask-panel-form" onSubmit={submit}>
          <input
            className="ask-panel-input"
            value={draft}
            onChange={e => setDraft(e.target.value)}
            placeholder="Ask about a professor, a course, or the site…"
            aria-label="Your question"
            tabIndex={open ? 0 : -1}
          />
          <button
            className="ask-panel-send"
            type="submit"
            disabled={pending}
            aria-label="Send"
            tabIndex={open ? 0 : -1}
          >
            <svg
              xmlns="http://www.w3.org/2000/svg"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <line x1="5" y1="12" x2="19" y2="12" />
              <polyline points="12 5 19 12 12 19" />
            </svg>
          </button>
        </form>
      </div>

      <button
        className="ask-widget-close"
        onClick={() => setOpen(false)}
        aria-label="Close the assistant"
        aria-hidden={!open}
        tabIndex={open ? 0 : -1}
      >
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <line x1="18" y1="6" x2="6" y2="18" />
          <line x1="6" y1="6" x2="18" y2="18" />
        </svg>
      </button>
    </div>
    </>
  );
};

export default AskWidget;
