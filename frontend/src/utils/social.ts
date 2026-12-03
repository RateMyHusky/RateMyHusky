export const INSTAGRAM_URL = 'https://www.instagram.com/ratemyhusky/';
export const CHROME_EXTENSION_URL = 'https://chromewebstore.google.com/detail/ratemyhusky/mclablclbfgbkhnhjmojmofhomllgkja';

type UAData = { brands?: { brand: string }[]; mobile?: boolean; platform?: string };
type NavLike = { userAgent: string; userAgentData?: UAData };

/** Desktop Chromium (Chrome, Edge, Brave, Opera, Arc...) is what can install from
 *  the Chrome Web Store. Safari, Firefox, phones and Android tablets can't: an
 *  Android tablet reports mobile=false, so its platform is checked too. */
export function canInstallChromeExtension(
  nav: NavLike | undefined = typeof navigator === 'undefined' ? undefined : (navigator as NavLike),
): boolean {
  if (!nav) return false;
  const uaData = nav.userAgentData;
  const ua = nav.userAgent;
  if (/Android/i.test(uaData?.platform ?? '') || /Android/.test(ua)) return false;
  if (uaData?.brands) {
    return !uaData.mobile && uaData.brands.some(b => /Chromium/i.test(b.brand));
  }
  return /(Chrome|Chromium|Edg)\//.test(ua) && !/Mobi|CriOS|EdgiOS/.test(ua);
}

/** The accessible name for a group of these links, matching what is shown. */
export function socialLabel(showChrome: boolean): string {
  return showChrome ? 'RateMyHusky on Instagram and Chrome' : 'RateMyHusky on Instagram';
}

const DISMISSED_KEY = 'social_popup_dismissed';

// Storage can throw (private mode, blocked site data). The popup then shows
// again next visit, which is harmless.
export function socialPopupDismissed(): boolean {
  try {
    return localStorage.getItem(DISMISSED_KEY) === '1';
  } catch {
    return false;
  }
}

export function dismissSocialPopup(): void {
  try {
    localStorage.setItem(DISMISSED_KEY, '1');
  } catch {
    /* ignore */
  }
}
