// Run: npx tsx src/utils/social.selftest.ts
import { canInstallChromeExtension, socialLabel, socialPopupDismissed, dismissSocialPopup } from './social';

let failed = 0;
function check(name: string, got: unknown, want: unknown) {
  const ok = got === want;
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'}: ${name}${ok ? '' : ` (got ${String(got)}, want ${String(want)})`}`);
}

const chromium = [{ brand: 'Chromium' }, { brand: 'Google Chrome' }];
const winChromeUA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';
const tabletUA = 'Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';

check('desktop Chrome with userAgentData',
  canInstallChromeExtension({ userAgent: winChromeUA, userAgentData: { brands: chromium, mobile: false, platform: 'Windows' } }), true);
check('Android tablet: mobile=false but platform Android',
  canInstallChromeExtension({ userAgent: tabletUA, userAgentData: { brands: chromium, mobile: false, platform: 'Android' } }), false);
check('Android tablet without userAgentData',
  canInstallChromeExtension({ userAgent: tabletUA }), false);
check('Android phone',
  canInstallChromeExtension({ userAgent: tabletUA.replace('Safari', 'Mobile Safari'), userAgentData: { brands: chromium, mobile: true, platform: 'Android' } }), false);
check('desktop Safari',
  canInstallChromeExtension({ userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15' }), false);
check('desktop Firefox',
  canInstallChromeExtension({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0' }), false);
check('Chrome on iPhone',
  canInstallChromeExtension({ userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/130.0 Mobile/15E148 Safari/604.1' }), false);
check('desktop Edge without userAgentData',
  canInstallChromeExtension({ userAgent: winChromeUA + ' Edg/130.0' }), true);
check('no navigator', canInstallChromeExtension(undefined), false);

check('label with Chrome', socialLabel(true), 'RateMyHusky on Instagram and Chrome');
check('label without Chrome', socialLabel(false), 'RateMyHusky on Instagram');

// Node has no localStorage: both helpers must swallow the error.
check('dismissed reads as false when storage is missing', socialPopupDismissed(), false);
let threw = false;
try { dismissSocialPopup(); } catch { threw = true; }
check('dismiss does not throw when storage is missing', threw, false);

if (failed) {
  console.log(`${failed} FAILED`);
  process.exit(1);
}
console.log('ALL PASS');
