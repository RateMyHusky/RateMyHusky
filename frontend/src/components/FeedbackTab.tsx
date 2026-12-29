import { useState, useEffect, useRef, useCallback } from 'react';
import logo from '../assets/logo.jpg';
import Dropdown from './Dropdown';
import { submitFeedback } from '../api/api';
import { useAuth } from '../context/AuthContext';
import { useDialog } from '../utils/useDialog';
import { ASK_ENABLED } from '../config';
import './FeedbackTab.css';

declare global {
  interface Window {
    turnstile?: {
      render: (container: string | HTMLElement, options: Record<string, unknown>) => string;
      remove: (widgetId: string) => void;
      reset: (widgetId: string) => void;
    };
  }
}

const TURNSTILE_SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY;
if (!TURNSTILE_SITE_KEY && import.meta.env.PROD) {
  throw new Error('VITE_TURNSTILE_SITE_KEY environment variable is required in production');
}

// "incorrectdata" and "general" also stand for the merged "missing" and "feature",
// which server.py still accepts from cached bundles.
const feedbackOptions = [
  { value: 'bug', label: 'Bug Report' },
  { value: 'incorrectdata', label: 'Wrong or Missing Data' },
  { value: 'general', label: 'Idea or General Feedback' },
  { value: 'reviewreport', label: 'Report a Review' },
  { value: 'professor', label: 'Professor Page Request' },
  { value: 'datadeletion', label: 'Account Deletion' },
  { value: 'optout', label: 'Opt Out of Data Collection' },
  { value: 'banappeal', label: 'Ask Ban Appeal' },
].filter((o) => ASK_ENABLED || o.value !== 'banappeal');

// Mirror server.py's FEEDBACK_MAX_DESCRIPTION / FEEDBACK_MAX_EMAIL and its email pattern;
// public/maintenance.html copies them too (maxlength attributes and its submit handler).
const MAX_DESCRIPTION = 5000;
const MAX_EMAIL = 254;
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

// types where an email is required and (when signed in) the verified account id is sent,
// so we can respond and act on the right account
const ACCOUNT_TYPES = ['banappeal', 'datadeletion', 'optout'];
// also require an email, but carry no account id: a professor is confirmed at their
// Northeastern address, which the FAQ, Privacy Policy and Terms say we need
const EMAIL_REQUIRED_TYPES = [...ACCOUNT_TYPES, 'professor'];

const SIGN_IN_FOR_DELETION = "Please sign in first so we know which account's data to delete.";
const SIGN_IN_FOR_OPTOUT = 'Please sign in first so we know which account to opt out.';

const FeedbackTab = () => {
  const { user, loading: authLoading } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const [feedbackType, setFeedbackType] = useState('');
  // "Report a Review" is only offered when a review's Report link opened the form: picked by hand,
  // it wouldn't say which review.
  const [reviewRef, setReviewRef] = useState(''); // the link's prefilled text, which names the review
  const [description, setDescription] = useState('');
  const [email, setEmail] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [turnstileToken, setTurnstileToken] = useState('');
  const turnstileRef = useRef<HTMLDivElement>(null);
  const widgetIdRef = useRef<string | null>(null);
  const modalRef = useRef<HTMLDivElement>(null);
  const typeTriggerRef = useRef<HTMLButtonElement>(null);
  const descriptionRef = useRef<HTMLTextAreaElement>(null);
  const doneRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // A "Report" link on a review sends { type, description } to open the form prefilled.
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ type?: string; description?: string } | undefined>).detail;
      if (detail?.type) setFeedbackType(detail.type);
      if (detail?.type === 'reviewreport') setReviewRef(detail.description?.trim() ?? '');
      if (detail?.description) setDescription(detail.description);
      setIsOpen(true);
    };
    window.addEventListener('open-feedback', handler);
    return () => window.removeEventListener('open-feedback', handler);
  }, []);

  const renderTurnstile = useCallback(() => {
    if (!turnstileRef.current || !window.turnstile || !TURNSTILE_SITE_KEY) return;
    if (widgetIdRef.current !== null) {
      window.turnstile.remove(widgetIdRef.current);
      widgetIdRef.current = null;
    }
    widgetIdRef.current = window.turnstile.render(turnstileRef.current, {
      sitekey: TURNSTILE_SITE_KEY,
      callback: (token: string) => setTurnstileToken(token),
      'expired-callback': () => setTurnstileToken(''),
      theme: document.documentElement.classList.contains('dark') ? 'dark' : 'light',
      size: 'normal',
    });
  }, []);

  useEffect(() => {
    if (!isOpen || submitted) return;
    // Wait for Turnstile script to load
    const interval = setInterval(() => {
      if (window.turnstile) {
        clearInterval(interval);
        renderTurnstile();
      }
    }, 100);
    return () => {
      clearInterval(interval);
      if (widgetIdRef.current !== null && window.turnstile) {
        window.turnstile.remove(widgetIdRef.current);
        widgetIdRef.current = null;
      }
      setTurnstileToken('');
    };
  }, [isOpen, submitted, renderTurnstile]);

  const needsSignIn = feedbackType === 'datadeletion' || feedbackType === 'optout';
  const signInMessage = feedbackType === 'optout' ? SIGN_IN_FOR_OPTOUT : SIGN_IN_FOR_DELETION;

  const handleSubmit = async () => {
    if (!feedbackType || !description.trim()) {
      setError('Please select a feedback type and enter a description.');
      return;
    }
    if (needsSignIn && !user) {
      setError(signInMessage);
      return;
    }
    if (EMAIL_REQUIRED_TYPES.includes(feedbackType) && !email.trim()) {
      setError('Email is required for this request so we can respond.');
      return;
    }
    if (email.trim() && !EMAIL_PATTERN.test(email.trim())) {
      setError('Please enter a valid email address.');
      return;
    }
    if (!turnstileToken) {
      setError('Please complete the CAPTCHA verification.');
      return;
    }
    setError('');
    setLoading(true);
    try {
      // For ban-appeal / data-deletion, include the signed-in account id so we can locate
      // the ask_log rows; null when not logged in (the email body notes that case).
      const accountSub = ACCOUNT_TYPES.includes(feedbackType)
        ? (localStorage.getItem('auth_token') ?? undefined)
        : undefined;
      await submitFeedback({ feedbackType, description, email: email || undefined, turnstileToken, accountSub });
      setSubmitted(true);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('Sign in required')) {
        // the token expired after the page loaded, or there never was one
        setError(signInMessage);
      } else if (msg.includes('429') || msg.includes('limit')) {
        setError('Daily feedback limit reached. Please try again tomorrow.');
      } else if (msg.includes('Invalid email')) {
        setError('Please enter a valid email address.');
      } else if (msg.includes('too long')) {
        setError(`Please keep the description under ${MAX_DESCRIPTION.toLocaleString()} characters.`);
      } else if (msg.includes('CAPTCHA') || msg.includes('captcha')) {
        setError('CAPTCHA verification failed. Please try again.');
        if (widgetIdRef.current !== null && window.turnstile) {
          window.turnstile.reset(widgetIdRef.current);
        }
        setTurnstileToken('');
      } else {
        setError('Failed to send feedback. Please try again.');
      }
    } finally {
      setLoading(false);
    }
  };

  const resetForm = () => {
    setSubmitted(false);
    setFeedbackType('');
    setReviewRef('');
    setDescription('');
    setEmail('');
    setError('');
    setLoading(false);
    setTurnstileToken('');
  };

  // The draft (type, description, email) survives a close; only a successful submit clears it.
  const handleClose = () => {
    setIsOpen(false);
    setError('');
    if (submitted) resetForm();
    else if (!description.includes(reviewRef)) {
      // The draft no longer names the review, so it can't be sent as a report.
      setReviewRef('');
      if (feedbackType === 'reviewreport') setFeedbackType('');
    }
  };

  // A Report link prefills the type, so first focus goes to the description; otherwise the type picker.
  useDialog(isOpen, handleClose, modalRef, feedbackType ? descriptionRef : typeTriggerRef);

  useEffect(() => {
    if (submitted) doneRef.current?.focus();
  }, [submitted]);

  const getPlaceholder = () => {
    switch (feedbackType) {
      case 'bug':
        return "Describe the bug. What happened, and what did you expect to happen?";
      case 'incorrectdata':
        return "What's wrong or missing? Include the professor or course, a link to the page, and what it should say.";
      case 'banappeal':
        return "Explain why your access to Ask should be restored. Include any context about the questions you asked.";
      case 'datadeletion':
        return "Request deletion of your Ask data, bookmarks, course picks profile and browsing activity. We'll delete everything tied to your signed-in account.";
      case 'optout':
        return "Ask us to stop saving your browsing. We'll delete what we've saved and stop adding your student level and graduation year to new ratings. To delete your profile too, send an Account Deletion request.";
      case 'professor':
        return "Which page is yours, and what should we correct or remove? Use your Northeastern email below; we confirm every request there before acting.";
      case 'general':
        return "Share an idea for a feature, a suggestion, or anything else on your mind.";
      default:
        return "Describe your feedback here.";
    }
  };

  return (
    <>
      <button className="feedback-tab" onClick={() => setIsOpen(true)}>
        Feedback
      </button>
      <button className="feedback-fab" onClick={() => setIsOpen(true)} aria-label="Feedback">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
        </svg>
      </button>

      {isOpen && (
        <div className="feedback-overlay" onClick={handleClose}>
          <div
            ref={modalRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="feedback-dialog-title"
            className={`feedback-modal ${submitted ? 'feedback-modal-shrink' : ''}`}
            onClick={(e) => e.stopPropagation()}
          >
            <button type="button" className="feedback-close" onClick={handleClose} aria-label="Close feedback form">
              ×
            </button>

            {submitted ? (
              <div className="feedback-success">
                <div className="feedback-success-icon">✓</div>
                <h2 id="feedback-dialog-title" className="feedback-title">Thank You!</h2>
                <p className="feedback-success-msg">
                  We've received your feedback and appreciate you taking the time to help us improve RateMyHusky.
                </p>
                <button ref={doneRef} className="feedback-done-btn" onClick={handleClose}>
                  Done
                </button>
              </div>
            ) : (
              <>
                <div className="feedback-mascot">
                  <img src={logo} alt="RateMyHusky Mascot" className="feedback-mascot-img" />
                </div>

                <h2 id="feedback-dialog-title" className="feedback-title">Feedback Form</h2>
                <p className="feedback-subtitle">
                  Spotted something off? Got ideas? We'd love to hear from you.
                </p>

                {error && <p className="feedback-error">{error}</p>}

                <label id="feedback-type-label" className="feedback-label">
                  Type of Feedback <span className="feedback-required">*</span>
                </label>
                <Dropdown
                  className="feedback-dropdown"
                  options={feedbackOptions.filter((o) => reviewRef || o.value !== 'reviewreport')}
                  value={feedbackType}
                  onChange={setFeedbackType}
                  placeholder="Select Feedback Type"
                  ariaLabelledBy="feedback-type-label"
                  triggerRef={typeTriggerRef}
                />
                {needsSignIn && !authLoading && !user && (
                  <p className="feedback-note">
                    {feedbackType === 'optout'
                      ? "You're not signed in, so we can't tell which account to opt out. Sign in first, then send this request."
                      : "You're not signed in, so we can't tell which account's data to delete. Sign in first, then send this request."}
                  </p>
                )}

                <label htmlFor="feedback-description" className="feedback-label">
                  Description <span className="feedback-required">*</span>
                </label>
                <textarea
                  id="feedback-description"
                  ref={descriptionRef}
                  className="feedback-textarea"
                  placeholder={getPlaceholder()}
                  rows={4}
                  maxLength={MAX_DESCRIPTION}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />

                <label htmlFor="feedback-email" className="feedback-label">
                  Email {EMAIL_REQUIRED_TYPES.includes(feedbackType)
                    ? <span className="feedback-required">*</span>
                    : '(Optional)'}
                </label>
                <input
                  id="feedback-email"
                  className="feedback-input"
                  type="email"
                  maxLength={MAX_EMAIL}
                  placeholder="How should we contact you?"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />

                <div ref={turnstileRef} className="feedback-turnstile" />

                <button className="feedback-submit" onClick={handleSubmit} disabled={loading || !turnstileToken || (needsSignIn && authLoading)}>
                  {loading ? 'Sending...' : 'Submit'}
                </button>
                <span tabIndex={0} data-dialog-wrap />
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
};

export default FeedbackTab;