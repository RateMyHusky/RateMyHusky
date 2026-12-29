import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { saveProfile } from '../api/api';
import { useProfileStatus } from '../hooks/useProfileStatus';
import { markProfileSaved } from '../utils/profileStatus';
import {
  loadState, saveState, canShowProfilePrompt, markShown, markDismissed, markResume, takeResume,
  gradYearOptions, isLastQuestion, stepAfterYear, previousStep, canAdvance, toAnswers,
  PROFILE_DWELL_MS, PROFILE_SCROLL_DWELL_MS,
  type Step, type YearChoice, type RateGate,
} from '../utils/profilePrompt';
import { useDwell } from '../utils/useDwell';
import { track } from '../utils/ratePrompt';
import type { Program } from '../utils/programSearch';
import ProgramPicker from './ProgramPicker';
import SignInModal from './SignInModal';
import './RatePopup.css';
import './ProfilePopup.css';

interface Props {
  sectionRef: RefObject<HTMLElement | null>;
  gate: RateGate;
  onOpen?: () => void;
  // The page's own Rate button: the popup waits to open while it would cover it.
  avoidRef?: RefObject<HTMLElement | null>;
}

// A double tap's second tap can land on whatever just appeared under the finger, even the page behind
// when the popup shrinks, so a clear layer over the page takes taps this soon after the step, year or picks change.
const DOUBLE_TAP_MS = 400;
const RESIZE_MS = 280; // the step slide in ProfilePopup.css takes as long

interface Lists { majors: Program[]; minors: Program[] }

// Whether el is on screen or still further down, inside the popup's column. RatePopup.css makes that
// full width up to 768px, a centered card of at most 380px above. Its height depends on the step, so
// any height counts.
const underPopup = (el: HTMLElement) => {
  const r = el.getBoundingClientRect();
  const vw = window.innerWidth;
  const w = vw <= 768 ? vw : Math.min(380, vw - 32);
  return r.bottom > 0 && r.right > (vw - w) / 2 && r.left < (vw + w) / 2;
};

export default function ProfilePopup({ sectionRef, gate, onOpen, avoidRef }: Props) {
  const { user, loading } = useAuth();
  const status = useProfileStatus();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  // Once opened the dwell never re-arms, whatever happens to eligibility afterwards.
  const [launched, setLaunched] = useState(false);
  const [step, setStep] = useState<Step>(1);
  const [year, setYear] = useState<YearChoice>(null);
  const [majors, setMajors] = useState<string[]>([]);
  const [minors, setMinors] = useState<string[]>([]);
  const [lists, setLists] = useState<Lists | null>(null);
  const [signInOpen, setSignInOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const [listsFailed, setListsFailed] = useState(false);
  const [waitingForButton, setWaitingForButton] = useState(false);
  const waitingForGate = useRef(false);
  const resumeChecked = useRef(false);
  const resumed = useRef<ReturnType<typeof takeResume>>(null);
  // The save after a sign-in runs once; a failure leaves a Try again button instead of retrying on its own.
  const autoSaved = useRef(false);
  const titleRef = useRef<HTMLParagraphElement>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  // The popup's height just before a change, so it can ease to the new one.
  const heightBefore = useRef<number | null>(null);
  const resize = useRef<Animation | null>(null);
  // Which side the next step slides in from. None until the student moves, so opening has no slide.
  const [slide, setSlide] = useState<'forward' | 'back' | null>(null);
  // Set by the student's own moves only, so opening or resuming the popup never takes focus.
  const focusTitle = useRef(false);
  // Counts step, year and pick changes; back to 0 once the double-tap window has passed.
  const [shield, setShield] = useState(0);
  // Steps already sent to analytics, so going back doesn't count one twice.
  const trackedSteps = useRef(new Set<Step>());

  const eligible = !loading && (!user || (!!status && !status.exists));
  const clearResume = () => { takeResume(pathname, Date.now()); };

  // The dwell fired and the rate popup is out of the way: apply the cooldowns, then open.
  const tryShow = () => {
    const state = loadState();
    if (!state || !canShowProfilePrompt(state, Date.now())) return;
    if (avoidRef?.current && underPopup(avoidRef.current)) {
      setWaitingForButton(true);
      return;
    }
    saveState(markShown(state, Date.now()));
    setStep(1);
    setOpen(true);
    setLaunched(true);
    track('profile_prompt_shown', {});
  };

  const save = async () => {
    setSaving(true);
    setFailed(false);
    try {
      await saveProfile(toAnswers(year, majors, minors));
      markProfileSaved();
      track('profile_prompt_finished', {});
      setOpen(false);
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };

  useDwell(sectionRef, eligible && !launched ? PROFILE_DWELL_MS : null, () => {
    if (gate === 'shown') return;
    if (gate === 'pending') {
      waitingForGate.current = true;
      return;
    }
    tryShow();
  }, PROFILE_SCROLL_DWELL_MS);

  // A dwell that fired while the rate popup was undecided opens once that popup is known to stay away.
  useEffect(() => {
    if (!waitingForGate.current || gate === 'pending') return;
    waitingForGate.current = false;
    // The student may have signed in while waiting, into an account that already has a profile.
    if (gate === 'clear' && eligible) tryShow();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gate]);

  // Opens once a scroll, rotation or resize moves the Rate button out from under the popup.
  useEffect(() => {
    if (!waitingForButton) return;
    const onScroll = () => {
      if (avoidRef?.current && underPopup(avoidRef.current)) return;
      setWaitingForButton(false);
      if (eligible && gate !== 'shown') tryShow();
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waitingForButton, eligible, gate]);

  // Back from the phone's Google redirect, or from the FAQ after signing in there: reopen at the
  // sign-in step with the answers, which saves them below. No dwell, cooldown or new shown mark.
  useEffect(() => {
    if (loading) return;
    // Taken on the first check whatever the auth state, so a marker that isn't used here doesn't linger.
    if (!resumeChecked.current) {
      resumeChecked.current = true;
      resumed.current = takeResume(pathname, Date.now());
    }
    // The user can arrive later in this mount, after an /api/auth/me retry.
    const answers = resumed.current;
    if (!answers || !user || status === undefined) return;
    resumed.current = null;
    // The rate popup may have opened while the status loaded. A failed lookup (null) still reopens,
    // so the answers aren't dropped.
    if (!status?.exists && gate !== 'shown') {
      setYear(answers.year);
      setMajors(answers.majors);
      setMinors(answers.minors);
      setStep(4);
      setOpen(true);
      setLaunched(true);
    }
  }, [loading, user, status, pathname, gate]);

  // Signed in: close if the account already has a profile, so it isn't overwritten. At the sign-in step, save the answers.
  useEffect(() => {
    if (!open || !user || status === undefined) return;
    if (status?.exists) {
      takeResume(pathname, Date.now());
      setOpen(false);
      return;
    }
    if (step !== 4 || autoSaved.current) return;
    autoSaved.current = true;
    takeResume(pathname, Date.now());
    // A failed lookup (null) saves anyway: the student just answered, and a failed save shows Try again.
    void save();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, step, user, status, pathname]);

  useEffect(() => {
    if (open) onOpen?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (!open || trackedSteps.current.has(step)) return;
    trackedSteps.current.add(step);
    track('profile_prompt_step', { step: String(step) });
  }, [open, step]);

  useEffect(() => {
    if (!focusTitle.current) return;
    focusTitle.current = false;
    titleRef.current?.focus({ preventScroll: true });
  }, [step]);

  useLayoutEffect(() => {
    const from = heightBefore.current;
    heightBefore.current = null;
    const el = popupRef.current;
    if (from === null || !el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    resize.current?.cancel();
    const to = el.offsetHeight;
    if (from === to) return;
    resize.current = el.animate(
      [{ height: `${from}px`, overflowY: 'hidden' }, { height: `${to}px`, overflowY: 'hidden' }],
      { duration: RESIZE_MS, easing: 'cubic-bezier(0.4, 0, 0.2, 1)' },
    );
  }, [step, majors, minors]);

  useEffect(() => {
    if (!shield) return;
    const t = window.setTimeout(() => setShield(0), DOUBLE_TAP_MS);
    return () => window.clearTimeout(t);
  }, [shield]);

  useEffect(() => {
    if (!open || lists) return;
    let cancelled = false;
    import('../data/programs.json').then((m) => {
      if (!cancelled) setLists({ majors: m.majors, minors: m.minors });
    }).catch(() => {
      if (!cancelled) setListsFailed(true);
    });
    return () => { cancelled = true; };
  }, [open, lists]);

  // The live region stays mounted while empty: screen readers announce content added to an
  // existing region, not a region that arrives already filled.
  if (!open) return <><div key="live" aria-live="polite" /></>;

  const dismiss = () => {
    const state = loadState();
    // With the program list unavailable there was no way forward, so leaving isn't counted as a skip.
    if (state && !listsFailed) saveState(markDismissed(state, Date.now()));
    track('profile_prompt_dismissed', { step: String(step) });
    clearResume();
    setOpen(false);
  };

  const measure = () => { heightBefore.current = popupRef.current?.offsetHeight ?? null; };
  const goTo = (to: Step) => {
    setShield((n) => n + 1);
    setFailed(false);
    if (to === step) return;
    // A later sign-in at step 4 saves again.
    autoSaved.current = false;
    focusTitle.current = true;
    measure();
    setSlide(to > step ? 'forward' : 'back');
    setStep(to);
  };
  const pickYear = (y: number | 'grad') => {
    setYear(y);
    goTo(stepAfterYear(y, !!user));
  };

  const lastQuestion = step !== 4 && isLastQuestion(step, year);
  // Signed out, the last question leads to the sign-in step; signed in, it saves.
  const next = () => {
    if (!lastQuestion) goTo((step + 1) as Step);
    else if (user) void save();
    else goTo(4);
  };
  const savesHere = step === 4 || (lastQuestion && !!user);
  // Just signed in: whether the account already has a profile isn't known yet, so saving waits.
  const checking = savesHere && !!user && status === undefined;
  // Hidden while saving, including a signed-in step 4 that is about to save on its own.
  const canGoBack = step !== 1 && !saving && !(step === 4 && !!user && !failed);

  const title = {
    1: 'When do you graduate?',
    2: "What's your major?",
    3: 'Any minors? (optional)',
    4: user ? 'Saving your answers' : 'Last step: sign in to save',
  }[step];

  return (
    <>
      <div key="live" aria-live="polite">
      <div className="rate-popup profile-popup" ref={popupRef} role="region" aria-label="Course picks">
        <div className="profile-head">
          {canGoBack && (
            <button type="button" className="profile-back" aria-label="Back" onClick={() => goTo(previousStep(step, year))}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <polyline points="15 18 9 12 15 6" />
              </svg>
            </button>
          )}
          <div className="profile-bar" role="img" aria-label={step === 4 ? 'Questions done' : `Step ${step} of 3`}>
            {[1, 2, 3].map((n) => <i key={n} className={n <= step ? 'on' : undefined} />)}
          </div>
        </div>
        <div key={step} className={slide ? `profile-step ${slide}` : 'profile-step'}>
        <p className="rate-popup-text" ref={titleRef} tabIndex={-1}>{title}</p>

        {step === 1 && (
          <>
            <p className="profile-sub">
              We're building course suggestions for Northeastern students. Your answers help us get them right.
            </p>
            <div className="profile-years" role="group" aria-label="Expected graduation year">
              {[...gradYearOptions(Date.now()), 'grad' as const].map((y) => (
                <button
                  type="button"
                  key={y}
                  className={y === year ? 'profile-year on' : 'profile-year'}
                  aria-pressed={y === year}
                  disabled={saving}
                  onClick={() => pickYear(y)}
                >
                  {y === 'grad' ? 'Grad student' : y}
                </button>
              ))}
            </div>
          </>
        )}
        {step === 2 && <p className="profile-sub">Combined major? Type both, like "cs business".</p>}
        {(step === 2 || step === 3) && (
          <div aria-live="off">
          {lists ? (
          <ProgramPicker
            key={step}
            label={step === 2 ? 'Major' : 'Minor'}
            programs={step === 2 ? lists.majors : lists.minors}
            selected={step === 2 ? majors : minors}
            onChange={(next) => { setShield((n) => n + 1); measure(); (step === 2 ? setMajors : setMinors)(next); }}
            addLabel={step === 2 ? '+ Add another major' : '+ Add another minor'}
            otherLabel={step === 2 ? "My major isn't listed" : "My minor isn't listed"}
            placeholder={step === 2 ? 'Search majors' : 'Search minors'}
            noneText={step === 2 ? 'No majors match that.' : 'No minors match that.'}
          />
          ) : !listsFailed && <p className="profile-loading">Loading…</p>}
          </div>
        )}
        {step === 4 && !user && (
          <p className="profile-sub">Use your Husky account, so your answers are ready when course suggestions launch.</p>
        )}

        {savesHere && (
          <p className="profile-note">
            Your activity here helps tailor picks. <a href="/privacy#course-picks" target="_blank" rel="noopener noreferrer">Learn more</a>
          </p>
        )}
        {listsFailed && <p className="profile-error" role="alert">Couldn't load the program list. Try again later.</p>}
        {failed && <p className="profile-error" role="alert">Couldn't save that. Try again.</p>}

        {step === 4 ? (
          <button
            type="button"
            className="profile-btn"
            // Signed in, the save starts on its own; the button only retries one that failed.
            disabled={saving || (!!user && !failed)}
            onClick={() => {
              if (user) { void save(); return; }
              track('profile_prompt_signin_clicked', {});
              markResume(pathname, { year, majors, minors });
              setSignInOpen(true);
            }}
          >
            {user ? (failed ? 'Try again' : 'Saving…') : 'Sign in'}
          </button>
        ) : (step !== 1 || year !== null) && (
          <div className="profile-row">
            <button
              type="button"
              className="profile-btn"
              disabled={!canAdvance(step, year, majors) || saving || checking}
              onClick={next}
            >
              {lastQuestion && user ? 'Done' : 'Next'}
            </button>
          </div>
        )}
        </div>
        <button type="button" className="rate-popup-later" onClick={dismiss}>Skip for now</button>
      </div>
      </div>
      {/* Keeps focus where it is: the tap was a repeat, not a move. */}
      {shield > 0 && <div className="profile-shield" onMouseDown={(e) => e.preventDefault()} />}
      <SignInModal
        key="signin"
        open={signInOpen}
        // Leaving through the FAQ, Terms or Privacy link keeps the resume marker, so signing in
        // there and coming back to this page within 15 minutes saves the answers.
        onClose={(leaving) => { setSignInOpen(false); if (!leaving) clearResume(); }}
        reason="Sign in to save your answers."
      />
    </>
  );
}
