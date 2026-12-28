// Runnable self-check for spaRoutes (no unit-test framework is installed).
// Run: cd frontend && npm run test:routes (CI runs it too)
// Prints PASS/FAIL per check and exits non-zero on any failure.
import { readFileSync } from 'node:fs';
import { isUnknownRoute, notFoundPage } from './spaRoutes';
import { RATE_ENABLED } from './src/config';
import { config as middlewareConfig } from './middleware';

const fails: string[] = [];
const check = (label: string, cond: boolean) => {
  if (!cond) fails.push(label);
  console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
};

for (const p of ['/', '/professors', '/professors/', '/courses', '/departments', '/compare',
  '/bookmarks', '/account', '/account/bookmarks', '/terms', '/privacy', '/faq', '/faq/',
  '/FAQ', '/Compare/', '/professors/patrick-hurley', '/courses/cs3000', '/departments/khoury',
  '/Professors/alan-mislove', '/professors/a%2Fb', '/professors/x/',
  '/assets/index-abc123.js', '/logo.jpg', '/index.html',
  '/.well-known/security.txt', '/a/b/c.css'])
  check(`known: ${p}`, isUnknownRoute(p) === false);
for (const p of ['/asdf', '/privacy/x', '/professors/a/b', '/courses/cs3000/reviews',
  '/compare/x', '/account/x', '//asdf', '/bypass-redeem'])
  check(`unknown: ${p}`, isUnknownRoute(p) === true);
check(`/rate known iff RATE_ENABLED (${RATE_ENABLED})`, isUnknownRoute('/rate') === !RATE_ENABLED);

// Every route in App.tsx must be known, or crawlers get a 404 for it. Flag-gated routes
// count only while their flag is on.
const appSrc = readFileSync(new URL('./src/App.tsx', import.meta.url), 'utf8');
const appRoutes = [...appSrc.matchAll(/^.*<Route path="([^"]+)".*$/gm)];
check('App.tsx routes found', appRoutes.length >= 10);
// A <Route> split across lines or written as path={...} would be skipped by the scrape above.
check('every App.tsx <Route> is one line with path="..."',
  appRoutes.length === (appSrc.match(/<Route\b/g) ?? []).length);
for (const [line, path] of appRoutes) {
  if (path === '*') continue;
  const live = !line.includes('RATE_ENABLED &&') || RATE_ENABLED;
  check(`App.tsx route ${path}`, isUnknownRoute(path.replace(/:\w+/g, 'x')) === !live);
}

// The middleware matcher decides which paths skip the maintenance/preview gate. Only the
// exact static files may skip it; look-alike paths would get the app shell ungated.
const matcher = new RegExp('^' + middlewareConfig.matcher + '$');
for (const p of ['/favicon.png', '/logo.jpg', '/logo-mascot.png', '/maintenance.html', '/robots.txt',
  '/_vercel/insights/script.js', '/photos/abc.webp', '/assets/index-abc123.js'])
  check(`skips gate: ${p}`, !matcher.test(p));
for (const p of ['/', '/professors/x', '/api/stats', '/assets', '/favicon.pngx',
  '/favicon.png/x', '/logo.jpgfoo', '/logo-mascot.pngx', '/robots.txt/a', '/_vercelx', '/photosx'])
  check(`gated: ${p}`, matcher.test(p));

// A skipped folder path with no file behind it must 404, not hit the SPA rewrite, or it
// serves the app shell ungated. So every folder the matcher skips is excluded from the rewrite.
const vercelConfig = JSON.parse(readFileSync(new URL('./vercel.json', import.meta.url), 'utf8'));
const rewrite = new RegExp('^' + vercelConfig.rewrites[0].source + '$');
const skippedFolders = [...middlewareConfig.matcher.matchAll(/([\w-]+\/)(?=\||\)\.\*\)$)/g)].map(m => m[1]);
check('matcher skipped folders found', skippedFolders.length >= 3);
for (const f of skippedFolders)
  check(`not rewritten: /${f}missing`, !matcher.test(`/${f}missing`) && !rewrite.test(`/${f}missing`));

// Old URLs search engines still link to must 301 to the live page.
const redirect = (url: string) => {
  const [path, query] = url.split('?');
  const r = (vercelConfig.redirects ?? []).find((r: { source: string; has?: { key: string; value: string }[] }) =>
    new RegExp(`^${r.source}$`).test(path) &&
    (r.has ?? []).every(h => new RegExp(`^${h.value}$`).test(new URLSearchParams(query).get(h.key) ?? '')));
  return r && `${r.statusCode} ${path.replace(new RegExp(`^${r.source}$`), r.destination)}`;
};
for (const [from, to] of [['/professor/jessica-parr', '/professors/jessica-parr'], ['/search', '/professors'],
  ['/courses/CS-2500', '/courses/CS2500'], ['/courses/fina-2201', '/courses/fina2201'],
  ['/professor/jessica-parr/', '/professors/jessica-parr'], ['/search/', '/professors'], ['/courses/CS-2500/', '/courses/CS2500']]) {
  check(`301: ${from} -> ${to}`, redirect(from) === `301 ${to}`);
  check(`no second redirect: ${to}`, redirect(to) === undefined);
}
// The professor catalog only matches names, so a course code searched there finds nothing.
for (const q of ['CS2500', 'cs2500', 'CS+2500', 'CS%202500', 'CS-2500', 'FINA2201'])
  for (const path of ['/search', '/search/'])
    check(`301: ${path}?q=${q} -> /courses`, redirect(`${path}?q=${q}`) === '301 /courses');
for (const q of ['smith', 'CS', 'CS25000', ''])
  check(`301: /search?q=${q} -> /professors`, redirect(`/search?q=${q}`) === '301 /professors');
for (const p of ['/professor/', '/professor/a/b', '/searchx', '/search/x', '/courses/CS-2500/reviews',
  '/courses/CS-25000', '/courses/CS-2500-01', '/courses/CS2500/', '/professors/x/'])
  check(`not redirected: ${p}`, redirect(p) === undefined);
// Vercel rejects a bare modifier like `/?` that a plain RegExp accepts, so regex syntax must stay in (...).
for (const { source } of vercelConfig.redirects ?? [])
  check(`regex only inside groups: ${source}`, /^[\w/-]+$/.test(source.replace(/\([^()]*\)/g, '')));

const res = notFoundPage();
check('status 404', res.status === 404);
check('content-type', res.headers.get('content-type') === 'text/html; charset=utf-8');
check('cache-control', res.headers.get('cache-control') === 'private, max-age=3600');
check('x-crawler-404', res.headers.get('x-crawler-404') === '1');
const html = await res.text();
check('noindex', html.includes('<meta name="robots" content="noindex">'));
check('title', html.includes('<title>Not found | RateMyHusky</title>'));
check('home link', html.includes('href="/"'));

console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
process.exit(fails.length ? 1 : 0);
