import { CHROME_EXTENSION_URL, INSTAGRAM_URL, canInstallChromeExtension, socialLabel } from '../utils/social';
import './SocialLinks.css';

export const InstagramIcon = ({ size = 20 }: { size?: number }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false">
    <rect x="2.5" y="2.5" width="19" height="19" rx="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
    <circle cx="12" cy="12" r="4.3" fill="none" stroke="currentColor" strokeWidth="2" />
    <circle cx="17.4" cy="6.6" r="1.3" fill="currentColor" />
  </svg>
);

export const ChromeIcon = ({ size = 20 }: { size?: number }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false">
    <path d="M12 12 L2.47 6.5 A11 11 0 0 1 21.53 6.5 Z" fill="#DB4437" />
    <path d="M12 12 L21.53 6.5 A11 11 0 0 1 12 23 Z" fill="#F4B400" />
    <path d="M12 12 L12 23 A11 11 0 0 1 2.47 6.5 Z" fill="#0F9D58" />
    <circle cx="12" cy="12" r="5.2" fill="#fff" />
    <circle cx="12" cy="12" r="4" fill="#4285F4" />
  </svg>
);

/** One-colour Chrome mark for the navbar and footer, where the full-colour logo
 *  would draw too much attention. Takes the link's text colour. */
export const ChromeOutlineIcon = ({ size = 20 }: { size?: number }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false"
    fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="10" />
    <circle cx="12" cy="12" r="4" />
    <line x1="21.17" y1="8" x2="12" y2="8" />
    <line x1="3.95" y1="6.06" x2="8.54" y2="14" />
    <line x1="10.88" y1="21.94" x2="15.46" y2="14" />
  </svg>
);

/** The footer's quiet version, shown on every page that has a footer: a small
 *  Instagram icon, plus "Add to Chrome" where the extension can be installed. */
const SocialLinks = () => {
  const showChrome = canInstallChromeExtension();
  return (
    <nav className="footer-social" aria-label={socialLabel(showChrome)}>
      <a
        href={INSTAGRAM_URL}
        className="social-link social-link-instagram"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="RateMyHusky on Instagram"
        title="Follow us on Instagram"
      >
        <InstagramIcon size={18} />
      </a>
      {showChrome && (
        <a
          href={CHROME_EXTENSION_URL}
          className="social-link social-link-chrome"
          target="_blank"
          rel="noopener noreferrer"
          aria-label="Add the RateMyHusky extension to Chrome"
        >
          <ChromeOutlineIcon size={16} />
          <span>Add to Chrome</span>
        </a>
      )}
    </nav>
  );
};

export default SocialLinks;
