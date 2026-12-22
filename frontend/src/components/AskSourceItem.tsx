import { Link } from 'react-router-dom';
import type { ChatSource } from '../api/api';
import { quoteId } from '../utils/askWidget';

// Route state for links out of an answer. fromAsk lets the homepage scroll to /#goated;
// professor citations spread askPins onto it for the Professor page's highlighting.
const ASK_LINK_STATE = { fromAsk: true };

const SOURCE_LABEL: Record<string, string> = {
  reddit: "Reddit",
  rmp: "RateMyProfessor",
};

/** One cited quote under an answer: its [N] link, the site it came from, and the quote. Used by
    the paragraph answer and by each answer card's quotes dropdown. cited is every cited quote
    in the answer, so a professor link can carry all of that professor's pins. */
export default function AskSourceItem({ s, cited, askedAt, fallbackHref }: {
  s: ChatSource; cited: ChatSource[]; askedAt: number; fallbackHref: string | null;
}) {
  // Course citations win the course link (courses page has no pin behavior yet).
  const courseHref = s.course_code ? `/courses/${s.course_code.toLowerCase()}` : null;
  const profHref = s.professor_slug ? `/professors/${s.professor_slug}` : null;
  const href = courseHref ?? profHref ?? fallbackHref;
  // Pins only travel to professor pages, and only for citations whose destination
  // is a professor (no course_code). Carry every cited source sharing this slug.
  const pinToProfessor = !s.course_code && !!s.professor_slug;
  const sourcesForEntity = pinToProfessor
    ? cited
        .filter((o) => !o.course_code && o.professor_slug === s.professor_slug)
        .map((o) => ({ source: o.source ?? null, snippet: o.snippet }))
    : [];
  const linkProps = pinToProfessor
    ? {
        state: {
          ...ASK_LINK_STATE,
          askPins: {
            askedAt,
            clicked: { source: s.source ?? null, snippet: s.snippet },
            sources: sourcesForEntity,
          },
        },
      }
    : { state: ASK_LINK_STATE };
  return (
    <li id={quoteId(askedAt, s.source_id)}>
      {href ? (
        <Link className="ask-source-link" to={href} {...linkProps}>[{s.source_id}]</Link>
      ) : (
        <span className="ask-source-link">[{s.source_id}]</span>
      )}
      {/* The marker, badge and quote are spaced by margins on screen; copied text
          and screen readers need real separators, or they read
          "[1]RateMyProfessorI really…". Non-breaking spaces, since a hidden box
          drops a trailing ordinary one. */}
      <span className="visually-hidden">{' '}</span>
      <span className="ask-source-badge">{SOURCE_LABEL[s.source ?? ''] ?? 'Reddit'}</span>
      {(s.course || s.year) && (
        <>
          <span className="visually-hidden">{' '}</span>
          <span className="ask-source-meta">{[s.course, s.year].filter(Boolean).join(' · ')}</span>
        </>
      )}
      <span className="visually-hidden">{': '}</span>
      <span className="ask-source-snippet">{s.snippet}</span>
    </li>
  );
}
