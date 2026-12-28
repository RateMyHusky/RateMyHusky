import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { MAX_PROGRAMS, OTHER, hasMorePrograms, hasQuery, programLabeler, searchPrograms } from '../utils/programSearch';
import type { Program } from '../utils/programSearch';

interface ProgramPickerProps {
  label: string;
  programs: Program[];
  selected: string[];
  onChange: (next: string[]) => void;
  addLabel: string;
  otherLabel: string;
  placeholder: string;
  noneText: string;
}

const ProgramPicker = ({
  label, programs, selected, onChange, addLabel, otherLabel, placeholder, noneText,
}: ProgramPickerProps) => {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(-1);
  const [adding, setAdding] = useState(false);
  const listId = useId();
  const addRef = useRef<HTMLButtonElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const justPicked = useRef(false);

  const groups = useMemo(() => searchPrograms(programs, query, selected), [programs, query, selected]);
  const more = useMemo(() => hasMorePrograms(programs, query, selected), [programs, query, selected]);
  const labelOf = useMemo(() => programLabeler(programs), [programs]);
  const flat = groups.flatMap((g) => g.programs);
  const full = selected.length >= MAX_PROGRAMS;
  // The input shows until the first pick, then hides behind the add button.
  const showInput = !full && (selected.length === 0 || adding);
  const menuOpen = showInput && hasQuery(query);
  // The "not listed" row is the option after the last result.
  const showOther = !selected.includes(OTHER);
  const last = showOther ? flat.length : flat.length - 1;
  const hasOptions = menuOpen && last >= 0;
  // The first result is highlighted by default. With no results nothing is, so Enter can't pick "not listed" by accident.
  const first = flat.length ? 0 : -1;
  const current = Math.max(active, first);

  const add = (name: string) => {
    if (full || selected.includes(name)) return;
    justPicked.current = true;
    onChange([...selected, name]);
    setQuery('');
    setActive(-1);
    setAdding(false);
  };

  // The focused input unmounts on a pick; hand focus to the add button that replaces it,
  // or, once the list is full and that button is gone, to the new chip's remove button.
  useEffect(() => {
    if (!justPicked.current) return;
    justPicked.current = false;
    (addRef.current ?? [...(rootRef.current?.querySelectorAll<HTMLButtonElement>('.profile-chip button') ?? [])].at(-1))?.focus();
  }, [selected]);

  // The results scroll, so keep the highlighted option visible.
  useEffect(() => {
    document.getElementById(`${listId}-${current}`)?.scrollIntoView({ block: 'nearest' });
  }, [current, listId, groups]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' && menuOpen) {
      e.preventDefault();
      setActive(Math.min(current + 1, last));
    } else if (e.key === 'ArrowUp' && menuOpen) {
      e.preventDefault();
      setActive(Math.max(current - 1, first));
    } else if (e.key === 'Enter' && menuOpen && current >= 0) {
      e.preventDefault();
      add(flat[current]?.name ?? OTHER);
    } else if (e.key === 'Escape') {
      setQuery('');
    }
  };

  return (
    <div className="program-picker" ref={rootRef}>
      {selected.map((name) => {
        const text = labelOf(name);
        return (
          <span className="profile-chip" key={name}>
            {text}
            <button type="button" aria-label={`Remove ${text}`} onClick={() => onChange(selected.filter((n) => n !== name))}>
              &#10005;
            </button>
          </span>
        );
      })}
      {showInput && (
        <>
          <input
            className="profile-field"
            type="text"
            role="combobox"
            aria-label={label}
            placeholder={placeholder}
            aria-expanded={hasOptions}
            aria-controls={listId}
            aria-activedescendant={menuOpen && current >= 0 ? `${listId}-${current}` : undefined}
            aria-describedby={menuOpen && more ? `${listId}-more` : undefined}
            autoComplete="off"
            autoFocus={adding}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setActive(-1); }}
            onKeyDown={onKeyDown}
          />
          {/* Stays mounted while empty: a status that arrives already filled isn't announced. */}
          <p className="profile-menu-none" role="status">{menuOpen && flat.length === 0 ? noneText : ''}</p>
          {menuOpen && (
            <div className="profile-menu">
              {hasOptions && <div id={listId} role="listbox" aria-label={label}>
                <div className="profile-menu-scroll">
                  {groups.map((g) => (
                    <div role="group" aria-label={g.college} key={g.college}>
                      <div className="profile-menu-group">{g.college}</div>
                      {g.programs.map((p) => {
                        const i = flat.indexOf(p);
                        return (
                          <div
                            key={p.name}
                            id={`${listId}-${i}`}
                            role="option"
                            aria-selected={i === current}
                            className={i === current ? 'profile-menu-option hi' : 'profile-menu-option'}
                            onMouseDown={(e) => { e.preventDefault(); add(p.name); }}
                          >
                            {labelOf(p.name)}
                          </div>
                        );
                      })}
                    </div>
                  ))}
                </div>
                {more && <div className="profile-menu-more" id={`${listId}-more`} role="presentation">Keep typing to see more.</div>}
                {showOther && (
                  <div
                    id={`${listId}-${flat.length}`}
                    role="option"
                    aria-selected={current === flat.length}
                    className={current === flat.length ? 'profile-menu-option profile-menu-other hi' : 'profile-menu-option profile-menu-other'}
                    onMouseDown={(e) => { e.preventDefault(); add(OTHER); }}
                  >
                    {otherLabel}
                  </div>
                )}
              </div>}
            </div>
          )}
          {/* With nothing typed there is no list to hold this option, so it shows on its own. */}
          {!menuOpen && showOther && (
            <button type="button" className="profile-add" onClick={() => add(OTHER)}>{otherLabel}</button>
          )}
        </>
      )}
      {!showInput && !full && (
        <button type="button" className="profile-add" ref={addRef} onClick={() => setAdding(true)}>{addLabel}</button>
      )}
    </div>
  );
};

export default ProgramPicker;
