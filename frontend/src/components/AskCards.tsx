import { Link } from 'react-router-dom';
import type { AskCard, AskCards as AskCardsData, ChatResponse, ChatSource } from '../api/api';
import { basisLine, citeCount, ratingParts, stripCites, yearSpan } from '../utils/askWidget';
import AskSourceItem from './AskSourceItem';
import AskCitedText from './AskCitedText';

type QuestionResult = Extract<ChatResponse, { mode: 'question' }>;

const SITE: Record<string, string> = { rmp: 'RateMyProfessor', reddit: 'Reddit' };
const LINK_STATE = { fromAsk: true };

// Spacing on screen, a real separator for copied text and screen readers. Non-breaking, since
// a hidden box drops a trailing ordinary space.
const Sep = ({ text }: { text: string }) => <span className="visually-hidden">{text}</span>;

// A card as answers cached before topic rows show it: one line per site.
function LegacyCard({ card, cited, askedAt }: { card: AskCard; cited: ChatSource[]; askedAt: number }) {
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

const hrefOf = (card: AskCard) => card.kind === 'course'
  ? (card.course_code ? `/courses/${card.course_code.toLowerCase()}` : null)
  : (card.professor_slug ? `/professors/${card.professor_slug}` : null);

const titleOf = (card: AskCard) =>
  card.kind === 'course' && card.course_code ? `${card.course_code} ${card.name}` : card.name;

// Topic rows: a short label, then one line with its citations.
function Rows({ points, askedAt, quoteIds }: { points: NonNullable<AskCard['points']>; askedAt: number; quoteIds: number[] }) {
  return (
    <dl className="ask-rows">
      {points.map((p, i) => (
        <div key={`${p.label}-${i}`}>
          {p.label && <dt>{p.label}<Sep text={': '} /></dt>}
          <dd><AskCitedText text={p.text} askedAt={askedAt} quoteIds={quoteIds} /></dd>
        </div>
      ))}
    </dl>
  );
}

// A split opinion: a bar of how many quotes each side cites, then each side's line.
function Sides({ sides, askedAt, quoteIds }: { sides: NonNullable<AskCard['points']>; askedAt: number; quoteIds: number[] }) {
  const counts = sides.map((s) => citeCount(s.text));
  const total = counts.reduce((a, b) => a + b, 0) || 1;
  const label = sides.map((s, i) => `${counts[i]} ${s.label.toLowerCase() || 'other'}`).join(', ');
  return (
    <>
      <div className="ask-split" role="img" aria-label={label}>
        {counts.map((n, i) => <span key={i} style={{ width: `${(n / total) * 100}%` }} />)}
      </div>
      <div className="ask-sides">
        {sides.map((s, i) => (
          <div key={`${s.label}-${i}`} className="ask-side">
            <p className="ask-side-head">
              <span><i aria-hidden="true" />{s.label || 'Other'}</span>
              <small>{counts[i]} {counts[i] === 1 ? 'quote' : 'quotes'}</small>
            </p>
            <p><AskCitedText text={s.text} askedAt={askedAt} quoteIds={quoteIds} /></p>
          </div>
        ))}
      </div>
    </>
  );
}

// Who or what the answer is about: name, department and courses, the ratings in one line.
function Profile({ card }: { card: AskCard }) {
  const href = hrefOf(card);
  const people = card.kind === 'course' ? card.recent_professors : card.courses;
  // One item per line: the courses or professors are already a comma list.
  const sub = [card.department, people && people.length ? (card.kind === 'course' ? `Recent: ${people.join(', ')}` : people.join(', ')) : null]
    .filter((s): s is string => Boolean(s));
  const ratings = ratingParts(card);
  return (
    <section className="ask-profile" aria-label={card.name}>
      <p className="ask-profile-head">
        <b>{titleOf(card)}</b>
        {href && <><Sep text={' '} /><Link className="ask-card-link" to={href} state={LINK_STATE}>{card.kind === 'course' ? 'View course →' : 'View profile →'}</Link></>}
      </p>
      {sub.map((s) => <p key={s} className="ask-profile-sub">{s}</p>)}
      <p className="ask-profile-stats">{ratings.length ? ratings.map((r) => <span key={r}>{r}</span>) : <span>No ratings yet</span>}</p>
    </section>
  );
}

// A comparison: one row per professor or course, the pick first marked, its lines under it.
function Compare({ entities, askedAt, quoteIds }: { entities: AskCard[]; askedAt: number; quoteIds: number[] }) {
  return (
    <ul className="ask-compare">
      {entities.map((c, i) => {
        const href = hrefOf(c);
        const stat = c.rating != null
          ? `${c.rating.toFixed(1)}/5${c.total_reviews ? `, ${c.total_reviews} ${c.total_reviews === 1 ? 'rating' : 'ratings'}` : ''}`
          : 'No ratings yet';
        return (
          <li key={`${c.professor_slug ?? c.course_code ?? c.name}-${i}`}>
            <p className="ask-compare-head">
              <span>
                {c.pick && <span className="ask-pick">Top pick</span>}
                {href ? <Link className="ask-compare-name" to={href} state={LINK_STATE}>{titleOf(c)}</Link> : <b className="ask-compare-name">{titleOf(c)}</b>}
              </span>
              <span className="ask-compare-stat">{stat}</span>
            </p>
            {(c.points ?? []).map((p, j) => (
              <p key={j} className="ask-compare-line">
                {p.label && <b>{p.label}: </b>}<AskCitedText text={p.text} askedAt={askedAt} quoteIds={quoteIds} />
              </p>
            ))}
            {!(c.points ?? []).length && <p className="ask-compare-line ask-muted">Nothing specific in reviews yet</p>}
          </li>
        );
      })}
    </ul>
  );
}

/** A professor or course answer: a one-line verdict, then topic rows (or both sides of a split
    opinion, or one row per entity in a comparison), who it's about, and one footer that says
    where the quotes are from and opens them. Answers cached before topic rows keep the old
    one-card-per-entity view. cited is every quote the answer cites. */
export default function AskCards({ cards, result, cited, askedAt }: {
  cards: AskCardsData; result: QuestionResult; cited: ChatSource[]; askedAt: number;
}) {
  const quoteIds = cited.map((q) => q.source_id);
  const topicRows = cards.entities.some((c) => c.points !== undefined);
  if (!topicRows) {
    return (
      <>
        <p className="ask-answer">
          <AskCitedText text={cards.summary} askedAt={askedAt} quoteIds={quoteIds} />
        </p>
        {cards.entities.map((c, i) => (
          <LegacyCard key={`${c.professor_slug ?? c.course_code ?? c.name}-${i}`} card={c} cited={cited} askedAt={askedAt} />
        ))}
        <p className="ask-disclaimer">{result.disclaimer}</p>
      </>
    );
  }
  const multi = cards.entities.length > 1;
  const one = cards.entities[0];
  const points = one?.points ?? [];
  const sides = points.filter((p) => p.kind === 'side');
  const rows = points.filter((p) => p.kind !== 'side');
  const basis = [basisLine(cited), yearSpan(cited)].filter(Boolean).join(', ');
  const fallbackHref = one ? hrefOf(one) : null;
  return (
    <>
      <p className="ask-verdict">{stripCites(cards.summary)}</p>
      {/* Every row the server kept is shown, as the flat answer has them: a split opinion
          (2+ sides) as Sides with any topic rows after it, else every row, a lone side too. */}
      {multi
        ? <Compare entities={cards.entities} askedAt={askedAt} quoteIds={quoteIds} />
        : sides.length >= 2
          ? <>
              <Sides sides={sides} askedAt={askedAt} quoteIds={quoteIds} />
              {rows.length > 0 && <Rows points={rows} askedAt={askedAt} quoteIds={quoteIds} />}
            </>
          : points.length > 0 && <Rows points={points} askedAt={askedAt} quoteIds={quoteIds} />}
      {!multi && one && <Profile card={one} />}
      {cited.length > 0 ? (
        <details className="ask-foot">
          <summary>{basis && <span>{basis}</span>}<b>Show quotes</b></summary>
          <ol className="ask-sources">
            {cited.map((s) => (
              <AskSourceItem key={s.source_id} s={s} cited={cited} askedAt={askedAt} fallbackHref={fallbackHref} />
            ))}
          </ol>
        </details>
      ) : (
        <p className="ask-foot ask-muted">No student comments yet</p>
      )}
      <p className="ask-disclaimer">{result.disclaimer}</p>
    </>
  );
}
