// Runnable self-check for gaTracker (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/gaTracker.selftest.ts
import { readFileSync } from 'node:fs';
import { argv } from 'node:process';
import { mock } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createGaTracker, SEARCH_SETTLE_MS, TITLE_POLL_MS, TITLE_WAIT_MS } from './gaTracker';

const O = 'https://ratemyhusky.com';

function selftest(): number {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };
  mock.timers.enable({ apis: ['setTimeout'] });
  // One ms at a time: a single big tick skips timers that are set again inside it.
  const tick = (ms: number) => { for (let n = 0; n < ms; n++) mock.timers.tick(1); };

  // A tracker that landed on `path`, with everything it sends in `sent` as "event|location|title|term".
  const land = (path: string, landingTitle = 'Catalog') => {
    const sent: string[] = [];
    const page = { title: landingTitle };
    const t = createGaTracker(
      (e, p) => sent.push([e, p.page_location.replace(O, ''), p.page_title, p.search_term ?? p.page_referrer.replace(O, '')].join('|')),
      () => page.title, 'Default');
    const go = (to: string, pop = false) => {
      const [pathname, qs] = to.split('?');
      t.navigate(O, pathname, qs ? `?${qs}` : '', pop);
    };
    go(path, true);
    return { sent, page, go, flush: t.flush };
  };
  const is = (sent: string[], ...want: string[]) => JSON.stringify(sent) === JSON.stringify(want);

  const a = land('/courses');
  tick(TITLE_WAIT_MS);
  check('the landing page view is left to gtag config', is(a.sent));
  a.page.title = 'Default';
  a.go('/courses/cs2500');
  tick(700);
  check('a page view waits for the title', is(a.sent));
  a.page.title = 'CS2500';
  tick(TITLE_POLL_MS);
  check('and is sent once with it', is(a.sent, 'page_view|/courses/cs2500|CS2500|/courses'));
  tick(TITLE_WAIT_MS);
  check('and never again', a.sent.length === 1);

  const b = land('/courses');
  b.page.title = 'Default';
  b.go('/terms');
  tick(TITLE_WAIT_MS);
  check('a page with no title of its own is still counted', is(b.sent, 'page_view|/terms|Default|/courses'));

  const c = land('/courses');
  c.page.title = 'Default';
  c.go('/courses/cs2500');
  c.page.title = 'Catalog';
  c.go('/courses', true);
  tick(TITLE_POLL_MS);
  check('a page left before its title loads keeps the default title',
    is(c.sent, 'page_view|/courses/cs2500|Default|/courses', 'page_view|/courses|Catalog|/courses/cs2500'));

  const typed = 'view_search_results|/courses?q=cs|Catalog|cs';
  const d = land('/courses');
  d.go('/courses?q=c');
  tick(1000);
  d.go('/courses?q=cs');
  tick(SEARCH_SETTLE_MS - 1);
  check('a partial term is not sent', is(d.sent));
  tick(1);
  check('a settled term is sent once', is(d.sent, typed));

  const e = land('/courses');
  e.go('/courses?q=cs');
  tick(500);
  e.go('/courses?q=cs&sort=alpha');
  e.go('/courses?q=cs+&sort=alpha');
  tick(1000);
  check('a sort or trailing space does not drop the term', is(e.sent, typed));

  const f = land('/courses');
  f.go('/courses?q=cs');
  f.go('/courses');
  tick(SEARCH_SETTLE_MS);
  check('a cleared term is not sent', is(f.sent));

  const g = land('/courses');
  g.go('/courses?q=cs');
  g.page.title = 'CS2500';
  g.go('/courses/cs2500');
  tick(SEARCH_SETTLE_MS);
  check('a term left early belongs to the page it was typed on',
    is(g.sent, typed, 'page_view|/courses/cs2500|CS2500|/courses?q=cs'));

  const h = land('/', 'Home');
  h.page.title = 'Catalog';
  h.go('/courses?q=cs');
  tick(TITLE_POLL_MS);
  check('a homepage search is sent', is(h.sent, 'page_view|/courses?q=cs|Catalog|/', typed));
  h.go('/courses/cs2500');
  tick(TITLE_POLL_MS);
  h.sent.length = 0;
  h.go('/courses?q=cs', true);
  tick(SEARCH_SETTLE_MS);
  check('Back to a search does not repeat it', is(h.sent, 'page_view|/courses?q=cs|Catalog|/courses/cs2500'));

  const j = land('/courses');
  j.go('/courses?q=cs');
  tick(SEARCH_SETTLE_MS);
  j.go('/courses?q=cs&sort=alpha');
  j.go('/courses?q=math&sort=alpha');
  tick(SEARCH_SETTLE_MS);
  j.sent.length = 0;
  j.go('/courses?q=cs', true);
  tick(SEARCH_SETTLE_MS);
  check('Back between searches on one catalog does not repeat the older one', is(j.sent));
  j.go('/courses?q=math&sort=alpha', true);
  tick(SEARCH_SETTLE_MS);
  check('Forward does not repeat the newer one', is(j.sent));
  j.go('/courses?q=bio&sort=alpha');
  tick(SEARCH_SETTLE_MS);
  check('a term typed after Back or Forward is sent', is(j.sent, 'view_search_results|/courses?q=bio&sort=alpha|Catalog|bio'));

  const k = land('/courses?q=cs');
  k.go('/courses?q=math&sort=alpha');
  tick(500);
  k.go('/courses?q=cs', true);
  k.go('/courses?q=math&sort=alpha', true);
  tick(SEARCH_SETTLE_MS);
  check('Back before a term settles sends it once', is(k.sent, 'view_search_results|/courses?q=math&sort=alpha|Catalog|math'));

  // "math" was sent and is being deleted, one key at a time, when the student leaves.
  const deleting = (leave: (t: ReturnType<typeof land>) => void) => {
    const t = land('/courses?q=cs');
    t.go('/courses?q=math&sort=alpha');
    tick(SEARCH_SETTLE_MS);
    t.sent.length = 0;
    t.go('/courses?q=mat&sort=alpha');
    t.go('/courses?q=ma&sort=alpha');
    leave(t);
    tick(SEARCH_SETTLE_MS);
    return t.sent.filter(s => s.startsWith('view_search_results'));
  };
  check('Back while deleting a sent term does not send the rest of it', is(deleting(t => t.go('/courses?q=cs', true))));
  check('nor does opening a page', is(deleting(t => t.go('/courses/cs2500'))));
  check('nor does closing the tab', is(deleting(t => t.flush())));
  check('nor does deleting a term reached with Back', is(deleting(t => {
    t.go('/courses?q=cs', true);
    t.go('/courses?q=c');
    t.go('/courses/cs2500');
  })));
  check('a sent term shortened and left to settle is sent', is(deleting(() => {}), 'view_search_results|/courses?q=ma&sort=alpha|Catalog|ma'));

  const l = land('/courses');
  l.go('/courses?q=css');
  l.go('/courses?q=cs');
  l.flush();
  check('a typo fixed before anything was sent still counts', is(l.sent, typed));

  const m = land('/courses');
  m.go('/courses?q=cs2500');
  tick(SEARCH_SETTLE_MS);
  m.sent.length = 0;
  m.go('/courses?q=c');
  m.go('/courses?q=cs');
  m.flush();
  check('a shorter term typed over a sent one still counts', is(m.sent, typed));

  const i = land('/courses');
  i.go('/courses?q=cs');
  i.flush();
  i.flush();
  tick(SEARCH_SETTLE_MS);
  check('closing the tab sends the waiting term once', is(i.sent, typed));

  mock.timers.reset();
  const app = readFileSync(new URL('../App.tsx', import.meta.url), 'utf8');
  check('App mounts the tracker', app.includes('<GaPageViews />') && app.includes('gaTracker.navigate('));

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  process.exit(selftest());
}
