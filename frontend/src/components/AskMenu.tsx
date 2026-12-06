import { useEffect, useId, useRef, useState } from 'react';
import { groupOptions, usesDropdowns } from '../utils/askWidget';
import type { AskOption } from '../utils/askWidget';

/* A bot reply's follow-up buttons. Up to CHIP_LIMIT stay a row of chips; a longer list
   (the full help menu) becomes one dropdown per group, at most one open at a time, so
   the reply stays a few lines tall on a phone instead of filling the panel.

   `label` names the single dropdown a long list without groups gets. */
export default function AskMenu({ options, label, onPick }: {
  options: readonly AskOption[];
  label: string;
  onPick: (id: string) => void;
}) {
  const [openGroup, setOpenGroup] = useState<number | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const baseId = useId();

  // An opened group near the bottom of the log would open out of sight: bring it in.
  useEffect(() => {
    if (openGroup === null) return;
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    listRef.current?.scrollIntoView({ block: 'nearest', behavior: reduce ? 'auto' : 'smooth' });
  }, [openGroup]);

  if (!usesDropdowns(options)) {
    return (
      <div className="ask-chips">
        {options.map((o) => (
          <button key={o.id} type="button" className="ask-chip" onClick={() => onPick(o.id)}>
            {o.title}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="ask-menu">
      {groupOptions(options, label).map((g, i) => {
        const open = openGroup === i;
        const listId = `${baseId}-group-${i}`;
        return (
          <div key={g.label} className={`ask-menu-group${open ? ' open' : ''}`}>
            <button
              type="button"
              className="ask-menu-toggle"
              aria-expanded={open}
              // Only while open: the list isn't rendered otherwise, and a dangling id is an error.
              aria-controls={open ? listId : undefined}
              onClick={() => setOpenGroup(open ? null : i)}
            >
              <span className="ask-menu-label">{g.label}</span>
              <span className="ask-menu-count" aria-hidden="true">{g.options.length}</span>
              <span className="visually-hidden">, {g.options.length} options</span>
              <svg className="ask-menu-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"
                strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <polyline points="6 9 12 15 18 9" />
              </svg>
            </button>
            {open && (
              <ul id={listId} className="ask-menu-list" ref={listRef}>
                {g.options.map((o) => (
                  <li key={o.id}>
                    <button type="button" className="ask-menu-item" onClick={() => onPick(o.id)}>
                      {o.title}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
