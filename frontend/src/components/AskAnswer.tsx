import { Fragment } from 'react';
import { Link } from 'react-router-dom';
import type { ChatResponse } from '../api/api';
import AskMenu from './AskMenu';
import AskCards from './AskCards';
import AskSourceItem from './AskSourceItem';
import AskCitedText from './AskCitedText';
import { correctionNote, matchOptions, stripCites, usableCards } from '../utils/askWidget';
import './AskAnswer.css';

// What a chip in an answer asks the host to do next: open a help topic, re-ask with a name,
// or ("No, other" on the site-help prompt) send the question on to the LLM.
// A name pick carries the professor's slug when the reply had one (same-name professors).
export type AskPick = { kind: 'help'; id: string } | { kind: 'name'; pick: string; slug?: string } | { kind: 'other' };

// Route state for links out of an answer. fromAsk lets the homepage scroll to /#goated;
// professor citations spread askPins onto it for the Professor page's highlighting.
const ASK_LINK_STATE = { fromAsk: true };

export default function AskAnswer({ result, askedAt, onPick }: { result: ChatResponse; askedAt: number; onPick?: (p: AskPick) => void }) {
  if (result.mode === 'question') {
    // Fallback entity (used when a source has no per-source tag, e.g. old cached answers).
    const fallbackHref = result.course_code
      ? `/courses/${result.course_code.toLowerCase()}`
      : result.professor_slug
      ? `/professors/${result.professor_slug}`
      : null;
    // Show a source only if it's actually cited. Prefer the backend's validated `cited` list
    // (handles grouped citations like [1, 2]); fall back to the substring probe for older
    // cached payloads that predate the field.
    const sources = result.sources ?? [];
    const cited = Array.isArray(result.cited)
      ? sources.filter((s) => result.cited!.includes(s.source_id))
      : sources.filter((s) => result.answer.includes(`[${s.source_id}]`));
    const cards = usableCards(result.cards);
    // A name Ask matched to its closest professor or course says so first.
    const note = correctionNote(result.entities);
    const noteLine = note && <p className="ask-correction">{note}</p>;
    if (cards) return <>{noteLine}<AskCards cards={cards} result={result} cited={cited} askedAt={askedAt} /></>;
    return (
      <>
        {noteLine}
        <p className="ask-answer">
          <AskCitedText text={result.answer} askedAt={askedAt} quoteIds={cited.map((q) => q.source_id)} />
        </p>
        {cited.length > 0 && (
          <ol className="ask-sources">
            {cited.map((s) => (
              <AskSourceItem key={s.source_id} s={s} cited={cited} askedAt={askedAt} fallbackHref={fallbackHref} />
            ))}
          </ol>
        )}
        <p className="ask-disclaimer">{result.disclaimer}</p>
      </>
    );
  }

  if (result.mode === 'disambiguation') {
    return (
      <>
        <p className="ask-answer">{result.message}</p>
        {result.matches.length > 0 && (
          <AskMenu
            options={matchOptions(result.matches)}
            label="Matches"
            onPick={(id) => {
              const m = result.matches.find((x) => (x.slug ?? x.pick ?? x.name) === id);
              if (m) onPick?.({ kind: 'name', pick: m.pick ?? m.name, slug: m.slug });
            }}
          />
        )}
      </>
    );
  }

  if (result.mode === 'error') {
    return <p className="ask-answer">{result.message}</p>;
  }

  if (result.mode === 'course_list' && result.metric && result.courses.some((c) => c.value != null)) {
    // A ranking: the list is the answer, one row per course with its score and count.
    const label = result.metric === 'difficulty' ? 'difficulty' : 'rating';
    return (
      <>
        <p className="ask-verdict">{stripCites(result.answer)}</p>
        <ol className="ask-rank">
          {result.courses.map((c) => (
            <li key={c.code}>
              <span className="ask-rank-name">
                <Link className="ask-rank-code" to={`/courses/${c.code.toLowerCase()}`} state={ASK_LINK_STATE}>{c.code}</Link>
                <span className="visually-hidden">{'\u00a0'}</span>
                {c.name}
              </span>
              {c.value != null && (
                <span className="ask-rank-score">
                  <b>{c.value.toFixed(2)}</b>
                  <span className="visually-hidden">{'\u00a0'}</span>
                  {c.ratings ? <small>{c.ratings} {c.ratings === 1 ? 'rating' : 'ratings'}</small> : null}
                </span>
              )}
            </li>
          ))}
        </ol>
        <p className="ask-foot ask-muted">
          {label === 'difficulty' ? 'Difficulty' : 'Rating'} out of 5. Courses with few ratings count less, so a high score from a handful of reviews can rank lower.
        </p>
        <p className="ask-disclaimer">{result.disclaimer}</p>
      </>
    );
  }

  if (result.mode === 'course_list') {
    return (
      <>
        <p className="ask-answer">{result.answer}</p>
        {result.courses.length > 0 && (
          <ol className="ask-sources">
            {result.courses.map((c) => (
              <li key={c.code}>
                <Link className="ask-source-link" to={`/courses/${c.code.toLowerCase()}`} state={ASK_LINK_STATE}>{c.code}</Link>
                <span className="visually-hidden">{' '}</span>
                <span className="ask-source-snippet">
                  {c.name}{c.rating != null ? ` (${c.rating.toFixed(1)}★)` : ''}
                </span>
              </li>
            ))}
          </ol>
        )}
        <p className="ask-disclaimer">{result.disclaimer}</p>
      </>
    );
  }

  if (result.mode === 'course_teachers') {
    const courseLabel = [result.course_code, result.course_name].filter(Boolean).join(' ');
    const note = correctionNote([{ name: courseLabel, corrected_from: result.corrected_from }]);
    return (
      <>
        {note && <p className="ask-correction">{note}</p>}
        <p className="ask-answer">
          {result.message}{' '}
          <Link className="ask-source-link" to={`/courses/${result.course_code.toLowerCase()}`} state={ASK_LINK_STATE}>
            Open {result.course_code}
          </Link>
        </p>
        {result.teachers.length > 0 && (
          <ol className="ask-sources">
            {result.teachers.map((t) => {
              // Each stat stays on one line; the list wraps between them, never inside one.
              const stats = [
                t.teaching_next && result.upcoming_term ? `teaching ${result.upcoming_term}` : null,
                `${t.rating.toFixed(1)}★`,
                t.num_ratings != null ? `${t.num_ratings} rating${t.num_ratings === 1 ? '' : 's'}` : null,
                t.difficulty != null ? `difficulty ${t.difficulty.toFixed(1)}` : null,
                t.last_reviewed ? `last reviewed ${t.last_reviewed.slice(0, 7)}` : null,
              ].filter((x): x is string => Boolean(x));
              return (
                <li key={t.slug ?? t.name}>
                  {t.slug ? (
                    <Link className="ask-source-link" to={`/professors/${t.slug}`} state={ASK_LINK_STATE}>{t.name}</Link>
                  ) : (
                    <span className="ask-source-link">{t.name}</span>
                  )}
                  <span className="visually-hidden">{' '}</span>
                  <span className="ask-source-snippet">
                    {stats.map((x, i) => (
                      <Fragment key={x}>
                        <span className="ask-stat">{x}</span>{i < stats.length - 1 ? ', ' : ''}
                      </Fragment>
                    ))}
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </>
    );
  }

  if (result.mode === 'site_help_choice') {
    return (
      <>
        <p className="ask-answer">{result.message}</p>
        <div className="ask-chips">
          {result.options.map((o) => (
            <button
              key={o.id}
              type="button"
              className="ask-chip"
              onClick={() => onPick?.({ kind: 'help', id: o.id })}
            >
              {o.title}
            </button>
          ))}
          <button type="button" className="ask-chip" onClick={() => onPick?.({ kind: 'other' })}>
            No, other
          </button>
        </div>
      </>
    );
  }

  if (result.mode === 'site_help') {
    return (
      <>
        <p className="ask-answer">{result.answer}</p>
        {result.links.length > 0 && (
          <ul className="ask-help-links">
            {result.links.map((l) => (
              <li key={l.href}>
                <Link className="ask-source-link" to={l.href} state={ASK_LINK_STATE}>{l.label}</Link>
              </li>
            ))}
          </ul>
        )}
        {result.menu && result.menu.length > 0 && (
          <AskMenu options={result.menu} label="Topics" onPick={(id) => onPick?.({ kind: 'help', id })} />
        )}
      </>
    );
  }

  // out_of_scope | thin_data | keyword — banner/message + any keyword comments
  type KeywordComment = {
    snippet?: string;
    link?: { type: 'professor' | 'course'; value: string } | null;
  };
  const keywordComments = (result.comments ?? []).slice(0, 3) as KeywordComment[];
  return (
    <>
      {(result.banner || result.message) && (
        <p className="ask-answer">{result.banner || result.message}</p>
      )}
      {keywordComments.length > 0 && (
        <ol className="ask-sources">
          {keywordComments.map((com, i) => {
            // [N] citation links to the matched professor/course profile; plain when none.
            const href = com.link
              ? com.link.type === 'course'
                ? `/courses/${com.link.value.toLowerCase()}`
                : `/professors/${com.link.value}`
              : null;
            // Keyword comments are Reddit-sourced. For a professor link, carry every visible
            // comment pinned to the same professor so the Professor page can hoist + highlight
            // them (same shape the LLM path sends); the clicked one drives the scroll.
            const pinToProfessor = com.link?.type === 'professor';
            const sourcesForEntity = pinToProfessor
              ? keywordComments
                  .filter((o) => o.link?.type === 'professor' && o.link.value === com.link!.value)
                  .map((o) => ({ source: 'reddit' as const, snippet: o.snippet ?? '' }))
              : [];
            const linkState = pinToProfessor
              ? {
                  ...ASK_LINK_STATE,
                  askPins: {
                    askedAt,
                    clicked: { source: 'reddit' as const, snippet: com.snippet ?? '' },
                    sources: sourcesForEntity,
                  },
                }
              : ASK_LINK_STATE;
            const marker = `[${i + 1}]`;
            return (
              <li key={i}>
                {href ? (
                  <Link className="ask-source-link" to={href} state={linkState}>{marker}</Link>
                ) : (
                  <span className="ask-source-link">{marker}</span>
                )}
                <span className="visually-hidden">{' '}</span>
                <span className="ask-source-snippet">{com.snippet}</span>
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}

