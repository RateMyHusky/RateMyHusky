import { useEffect, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ChromeIcon, InstagramIcon } from './SocialLinks';
import {
  CHROME_EXTENSION_URL,
  INSTAGRAM_URL,
  canInstallChromeExtension,
  dismissSocialPopup,
  socialLabel,
  socialPopupDismissed,
} from '../utils/social';
import './SocialPopup.css';

const SHOW_DELAY_MS = 2500;

/** Homepage only: a small card in the bottom-left corner that slides up shortly
 *  after the page loads, pointing to the Chrome extension and Instagram. It
 *  doesn't take focus or block the page. Closing it, or following either link,
 *  hides it for good on this browser; the footer keeps the same links. */
const SocialPopup = () => {
  const [visible, setVisible] = useState(false);
  const showChrome = canInstallChromeExtension();

  useEffect(() => {
    if (socialPopupDismissed()) return;
    const timer = window.setTimeout(() => setVisible(true), SHOW_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, []);

  if (!visible) return null;

  const dismiss = () => {
    setVisible(false);
    dismissSocialPopup();
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') dismiss();
  };

  return (
    <aside className="social-popup" aria-label={socialLabel(showChrome)} onKeyDown={onKeyDown}>
      <button type="button" className="social-popup-close" aria-label="Close" onClick={dismiss}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">
          <path d="M6 6 L18 18 M18 6 L6 18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        </svg>
      </button>
      <p className="social-popup-title">Take RateMyHusky with you</p>
      <p className="social-popup-text">
        {showChrome
          ? 'Search and compare professors while registering with our Chrome extension, and follow us for updates.'
          : 'Follow us on Instagram for updates and new features.'}
      </p>
      <div className="social-popup-actions">
        {showChrome && (
          <a
            href={CHROME_EXTENSION_URL}
            className="social-popup-btn social-popup-btn-primary"
            target="_blank"
            rel="noopener noreferrer"
            onClick={dismiss}
          >
            <ChromeIcon size={18} />
            <span>Add to Chrome</span>
          </a>
        )}
        <a
          href={INSTAGRAM_URL}
          className={`social-popup-btn${showChrome ? '' : ' social-popup-btn-primary'}`}
          target="_blank"
          rel="noopener noreferrer"
          onClick={dismiss}
        >
          <InstagramIcon size={18} />
          <span>Follow on Instagram</span>
        </a>
      </div>
    </aside>
  );
};

export default SocialPopup;
