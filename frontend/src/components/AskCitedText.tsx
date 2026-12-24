import { Fragment, type ReactNode } from 'react';
import { CITE_SHOWN, citationParts, quoteId } from '../utils/askWidget';

// Open the dropdown a quote sits in (an answer card's "Show quotes"), bring it into view and
// flash it, so the reader sees which review a claim came from.
function showQuote(askedAt: number, n: number) {
  const li = document.getElementById(quoteId(askedAt, n));
  if (!li) return;
  const details = li.closest('details');
  if (details) details.open = true;
  li.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  li.classList.remove('ask-quote-flash');
  void li.offsetWidth; // restart the animation on a second tap
  li.classList.add('ask-quote-flash');
}

/** Answer text with its [N] citations as small superscript links to the quotes under the
    answer. A run shows CITE_SHOWN numbers, then "+N" for the rest. A number with no quote
    shown (quoteIds lacks it) is plain text. */
export default function AskCitedText({ text, askedAt, quoteIds }: {
  text: string; askedAt: number; quoteIds: number[];
}) {
  const parts = citationParts(text);
  const out: ReactNode[] = [];
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i];
    if ('text' in p) { out.push(<Fragment key={i}>{p.text}</Fragment>); continue; }
    // Three numbers show as three; "+1" would save nothing.
    const cut = p.cites.length > CITE_SHOWN + 1 ? CITE_SHOWN : p.cites.length;
    const shown = p.cites.slice(0, cut);
    const more = p.cites.slice(cut);
    const link = (n: number, label: string, aria: string) =>
      quoteIds.includes(n) ? (
        <button key={label} type="button" className="ask-cite" aria-label={aria}
          onClick={() => showQuote(askedAt, n)}>{label}</button>
      ) : (
        <span key={label} className="ask-cite ask-cite-plain">{label}</span>
      );
    // The word before the run and any punctuation after it wrap together with it, so a
    // run never starts a line or leaves its period stranded on the next one.
    const prev = out.length && 'text' in (parts[i - 1] ?? {}) ? (parts[i - 1] as { text: string }).text : '';
    const lead = prev.match(/\S+$/)?.[0] ?? '';
    if (lead) out[out.length - 1] = <Fragment key={i - 1}>{prev.slice(0, prev.length - lead.length)}</Fragment>;
    const next = parts[i + 1];
    const punct = next && 'text' in next ? next.text.match(/^[.,;:!?)]+/)?.[0] ?? '' : '';
    if (punct) parts[i + 1] = { text: (next as { text: string }).text.slice(punct.length) };
    out.push(
      <span key={i} className="ask-cite-run">
        {lead}
        <sup className="ask-cites">
          {shown.map((n) => link(n, String(n), `Show quote ${n}`))}
          {more.length > 0 && link(more[0], `+${more.length}`,
            `Show quote ${more[0]} and ${more.length - 1} more`)}
        </sup>
        {punct}
      </span>,
    );
  }
  return <>{out}</>;
}
