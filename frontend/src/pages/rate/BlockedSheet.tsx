import { useEffect, useId, useRef } from 'react';
import { Link } from 'react-router-dom';
import type { BlockRule } from '../../api/api';
import { blockReason, highlightParts } from './commentBlock';

interface BlockedSheetProps {
  comment: string;
  rule?: BlockRule;
  matches: string[];
  updating: boolean;
  onEdit: () => void;
  onSkip: () => void;
}

// Fades the edge that has more text past it, so a phone (no visible scrollbar) still shows the box scrolls.
function fade(el: HTMLElement) {
  const up = el.scrollTop > 2;
  const down = el.scrollTop + el.clientHeight < el.scrollHeight - 2;
  const m = `linear-gradient(to bottom, ${up ? 'transparent' : '#000'}, #000 24px, #000 calc(100% - 24px), ${down ? 'transparent' : '#000'})`;
  el.style.webkitMaskImage = m;
  el.style.maskImage = m;
}

/* Why a comment was blocked, with the whole comment quoted and every match highlighted. A bottom
   sheet on a phone, a centred dialog from 1024px. Escape and a backdrop click act as Edit comment. */
export function BlockedSheet({ comment, rule, matches, updating, onEdit, onSkip }: BlockedSheetProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const editRef = useRef<HTMLButtonElement>(null);
  // A drag that starts in the quote and ends on the backdrop clicks the dialog too, so only a press that began there counts.
  const pressedBackdrop = useRef(false);
  const titleId = useId();
  const reasonId = useId();

  useEffect(() => {
    const d = ref.current;
    const box = boxRef.current;
    if (!d || !box) return;
    // Already open on StrictMode's second run.
    if (!d.open) d.showModal();
    editRef.current?.focus();
    // Opens with the first highlight in the middle of the box; one near either end lands as close as it can.
    const mark = box.querySelector('mark');
    if (mark) box.scrollTop = mark.offsetTop - (box.clientHeight - mark.offsetHeight) / 2;
    fade(box);
  }, []);

  return (
    <dialog
      ref={ref}
      className="rate-block"
      aria-labelledby={titleId}
      // Focus goes straight to Edit comment, so the reason is read out with the title.
      aria-describedby={reasonId}
      onCancel={(e) => {
        e.preventDefault();
        onEdit();
      }}
      // The dialog element itself is only hit on the backdrop: its content fills it.
      onPointerDown={(e) => {
        pressedBackdrop.current = e.target === e.currentTarget;
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget && pressedBackdrop.current) onEdit();
      }}
    >
      <div className="rate-block-body">
        <div className="rate-block-handle" aria-hidden="true" />
        <h2 className="rate-block-title" id={titleId}>Want to edit your comment?</h2>
        <p className="rate-block-reason" id={reasonId}>
          {blockReason(rule)} <Link to="/terms" className="rate-block-rules">Comment rules</Link>
        </p>
        <div className="rate-block-quote">
          <p className="rate-block-label" aria-hidden="true">Your comment</p>
          <div ref={boxRef} className="rate-block-text" tabIndex={0} role="region" aria-label="Your comment" onScroll={(e) => fade(e.currentTarget)}>
            {highlightParts(comment, matches).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : p.text))}
          </div>
        </div>
        <div className="rate-block-actions">
          <button ref={editRef} type="button" className="rate-block-edit" onClick={onEdit}>Edit comment</button>
          {!updating && <button type="button" className="rate-block-skip" onClick={onSkip}>Submit without comment</button>}
        </div>
      </div>
    </dialog>
  );
}
