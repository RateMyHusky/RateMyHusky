// Post-build check, run in CI after `npm run build`.
// - Every inline script in dist/index.html must have its sha256 in the CSP
//   script-src in vercel.json, or browsers report (and, once enforced, block) it.
// - Both built pages must keep the GA real_visit / automated_browser tags, with
//   the user property set before config so the first page view carries it.
// - Both pages must report to GA from the live site only.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const inlineScripts = (html) =>
  [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);

// Runs a page's GA script as if served from `hostname`; true if it configures the tag.
const reportsFrom = (script, hostname) => {
  const page = { location: { hostname }, navigator: {}, addEventListener() {} };
  page.window = page;
  runInNewContext(script, page);
  return page.dataLayer.some((args) => args[0] === 'config');
};

const csp = JSON.parse(read('vercel.json'))
  .headers.flatMap((h) => h.headers)
  // The policy that governs scripts: vercel.json also enforces a small baseline (no plugins,
  // base, form or framing) that has no script-src, so match on that, not the header name.
  .find((h) => h.key.startsWith('Content-Security-Policy') && h.value.includes('script-src')).value;

const errors = [];
for (const page of ['dist/index.html', 'dist/maintenance.html']) {
  const scripts = inlineScripts(read(page));
  if (page === 'dist/index.html') {
    for (const s of scripts) {
      const hash = `'sha256-${createHash('sha256').update(s).digest('base64')}'`;
      if (!csp.includes(hash)) errors.push(`${page}: inline script ${hash} is not in the vercel.json CSP`);
    }
  }
  const ga = scripts.find((s) => s.includes("gtag('config'"));
  if (!ga) {
    errors.push(`${page}: no inline gtag config script`);
    continue;
  }
  if (!ga.includes("gtag('event', 'real_visit')")) errors.push(`${page}: real_visit event missing`);
  const setAt = ga.indexOf('automated_browser');
  if (setAt < 0 || setAt > ga.indexOf("gtag('config'")) {
    errors.push(`${page}: automated_browser must be set before gtag config`);
  }
  for (const host of ['ratemyhusky.com', 'ratemyhusky-com.translate.goog']) {
    if (!reportsFrom(ga, host)) errors.push(`${page}: GA is silent on ${host}`);
  }
  for (const host of ['localhost', 'ratemyhusky-abc123.vercel.app']) {
    if (reportsFrom(ga, host)) errors.push(`${page}: GA reports from ${host}`);
  }
}

if (errors.length) {
  console.error(errors.join('\n'));
  process.exit(1);
}
console.log('Inline scripts match the CSP and keep the GA tags.');
