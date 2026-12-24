import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { Link } from 'react-router-dom';
import {
  loadState, saveState, canShowPopup, visitDay, markShown, markDismissed,
  popupDelay, triggerFor, rateHref, track, type PromptTrigger,
} from '../utils/ratePrompt';
import { useDwell } from '../utils/useDwell';
import { lastName } from '../pages/rate/rateFlow';
import './RatePopup.css';

interface Props {
  slug: string;
  profName: string;
  reviewsRef: RefObject<HTMLElement | null>;
  cardRef: RefObject<HTMLElement | null>;
  heroRef: RefObject<HTMLElement | null>;
  // Whether the rate card is on the page: a tab or filter change adds it without a scroll.
  cardShown: boolean;
  onDecided?: (shown: boolean) => void;
  // The profile popup is already open this page view, so this one stays off.
  suppressed?: boolean;
}

// On screen or still further down: a popup opened above a button would close as soon as it scrolled in.
const notPassed = (el: HTMLElement) => el.getBoundingClientRect().bottom > 0;

export default function RatePopup({ slug, profName, reviewsRef, cardRef, heroRef, cardShown, onDecided, suppressed }: Props) {
  const [trigger, setTrigger] = useState<PromptTrigger | null>(null);
  // Decided once per mount: StrictMode reruns the effect after the first run has saved today's date.
  const revisitRef = useRef<boolean | null>(null);
  const [delay, setDelay] = useState<number | null>(null);
  // Reports the decision once per mount, whichever path reaches it.
  const decidedRef = useRef(false);
  const onDecidedRef = useRef(onDecided);
  useEffect(() => { onDecidedRef.current = onDecided; });
  const decide = useCallback((shown: boolean) => {
    if (decidedRef.current) return;
    decidedRef.current = true;
    onDecidedRef.current?.(shown);
  }, []);

  useEffect(() => {
    const loaded = loadState();
    if (!loaded) {
      decide(false);
      return;
    }
    if (revisitRef.current === null) {
      const visit = visitDay(loaded, Date.now());
      revisitRef.current = visit.revisit;
      saveState(visit.state);
    }
    setDelay(popupDelay(revisitRef.current));
  }, [decide]);

  // The page's own Rate buttons: the hero one and the in-tab rate card. On phones the popup sits right on top of the hero one.
  const rateButtonAhead = useCallback(
    () => [heroRef, cardRef].some(ref => ref.current && notPassed(ref.current)),
    [heroRef, cardRef],
  );

  useDwell(reviewsRef, delay, signal => {
    // A Rate button on the page already asks, so the popup stays off for the rest of this page view.
    // A second ask would also spend one of the 3 dismissals.
    if (suppressed) return decide(false);
    if (rateButtonAhead()) return decide(false);
    const now = Date.now();
    const current = loadState();
    if (!current || !canShowPopup(current, slug, now)) return decide(false);
    saveState(markShown(current, now));
    const t = triggerFor(signal, revisitRef.current ?? false);
    setTrigger(t);
    track('rate_prompt_shown', { trigger: t });
    decide(true);
  });

  // A Rate button coming back into view closes the popup so it never covers one. Not counted as a skip.
  useEffect(() => {
    if (!trigger) return;
    const closeIfAhead = () => {
      if (!rateButtonAhead()) return;
      window.removeEventListener('scroll', closeIfAhead);
      track('rate_prompt_auto_closed', { trigger });
      setTrigger(null);
    };
    window.addEventListener('scroll', closeIfAhead, { passive: true });
    closeIfAhead();
    return () => window.removeEventListener('scroll', closeIfAhead);
  }, [trigger, rateButtonAhead, cardShown]);

  // The live region stays mounted while empty: screen readers announce content added to an
  // existing region, not a region that arrives already filled.
  if (!trigger) return <div aria-live="polite" />;

  const hide = () => setTrigger(null);
  const dismiss = () => {
    const current = loadState();
    if (current) saveState(markDismissed(current, Date.now()));
    track('rate_prompt_dismissed', { trigger });
    hide();
  };

  return (
    <div aria-live="polite">
    <div className="rate-popup" role="region" aria-label="Rate this professor">
      <p className="rate-popup-text">Took Prof. {lastName(profName)}? Help a Husky out and rate them.</p>
      <Link
        to={rateHref(slug, 'popup')}
        className="rate-popup-rate"
        onClick={() => { track('rate_prompt_clicked', { trigger }); hide(); }}
      >
        Rate
      </Link>
      <button type="button" className="rate-popup-later" onClick={dismiss}>Skip for now</button>
    </div>
    </div>
  );
}
