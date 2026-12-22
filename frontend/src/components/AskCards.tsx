import { Link } from 'react-router-dom';
import type { AskCard, AskCards as AskCardsData, ChatResponse, ChatSource } from '../api/api';
import { ratingParts } from '../utils/askWidget';
import AskSourceItem from './AskSourceItem';
import AskCitedText from './AskCitedText';

type QuestionResult = Extract<ChatResponse, { mode: 'question' }>;

const SITE: Record<string, string> = { rmp: 'RateMyProfessor', reddit: 'Reddit' };
const LINK_STATE = { fromAsk: true };

// Spacing on screen, a real separator for copied text and screen readers. Non-breaking, since
// a hidden box drops a trailing ordinary space.
const Sep = ({ text }: { text: string }) => <span className="visually-hidden">{text}</span>;

function Card({ card, cited, askedAt }: { card: AskCard; cited: ChatSource[]; askedAt: number }) {
  const href = card.kind === 'course'
    ? (card.course_code ? `/courses/${card.course_code.toLowerCase()}` : null)
    : (card.professor_slug ? `/professors/${card.professor_slug}` : null);
  const title = card.kind === 'course' && card.course_code ? `${card.course_code} · ${card.name}` : card.name;
  const people = card.kind === 'course' ? card.recent_professors : card.courses;
  const ratings = ratingParts(card);
  const mine = cited.filter((s) => card.source_ids.includes(s.source_id));

  return (
    <section className="ask-card" aria-label={card.name}>
      <header className="ask-card-head">
        <span className="ask-card-title">
          {title}
          {card.department && <span className="ask-card-dept"> · {card.department}</span>}
        </span>
        {href && (
          <>
            <Sep text={' '} />
            <Link className="ask-card-link" to={href} state={LINK_STATE}>
              {card.kind === 'course' ? 'View course →' : 'View profile →'}
            </Link>
          </>
        )}
      </header>

      <dl className="ask-card-facts">
        {people && people.length > 0 && (
          <div>
            <dt>{card.kind === 'course' ? 'Recent professors' : 'Courses'}<Sep text={': '} /></dt>
            <dd>{people.join(', ')}</dd>
          </div>
        )}
        <div>
          <dt>Ratings<Sep text={': '} /></dt>
          <dd>{ratings.length > 0 ? ratings.join(' · ') : 'No ratings yet'}</dd>
        </div>
      </dl>

      {card.says.length > 0 && (
        <>
          <p className="ask-card-says-head">What students say</p>
          <dl className="ask-card-facts ask-card-says">
            {card.says.map((s) => (
              <div key={s.source}>
                <dt>{SITE[s.source]}<Sep text={': '} /></dt>
                <dd><AskCitedText text={s.text} askedAt={askedAt} quoteIds={mine.map((q) => q.source_id)} /></dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {card.source_ids.length === 0 && <p className="ask-card-empty">No student comments yet</p>}

      {mine.length > 0 && (
        <details className="ask-card-quotes">
          <summary>Show quotes ({mine.length})</summary>
          <ol className="ask-sources">
            {mine.map((s) => (
              <AskSourceItem key={s.source_id} s={s} cited={cited} askedAt={askedAt} fallbackHref={href} />
            ))}
          </ol>
        </details>
      )}
    </section>
  );
}

/** A professor or course answer as cards: the one-sentence answer, then one card per
    professor or course, each with its quotes in a closed dropdown. cited is every quote the
    answer cites (AskAnswer works it out the same way for the paragraph view). */
export default function AskCards({ cards, result, cited, askedAt }: {
  cards: AskCardsData; result: QuestionResult; cited: ChatSource[]; askedAt: number;
}) {
  return (
    <>
      <p className="ask-answer">
        <AskCitedText text={cards.summary} askedAt={askedAt} quoteIds={cited.map((q) => q.source_id)} />
      </p>
      {cards.entities.map((c, i) => (
        <Card key={`${c.professor_slug ?? c.course_code ?? c.name}-${i}`} card={c} cited={cited} askedAt={askedAt} />
      ))}
      <p className="ask-disclaimer">{result.disclaimer}</p>
    </>
  );
}
