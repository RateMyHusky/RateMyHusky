// Runnable self-check for the crawler snapshot path in middleware.ts.
// Run: cd frontend && npx tsx middleware.selftest.ts
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';

const SURVIVOR = 'https://ratemyhusky.com/professors/laurance-ginsberg';

async function selftest(): Promise<number> {
  process.env.RAILWAY_ORIGIN = 'https://origin.test';
  process.env.PRERENDER_ENABLED = 'true';
  const { default: middleware } = await import('./middleware');

  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };

  const realFetch = globalThis.fetch;
  let init: RequestInit | undefined;
  const run = async (reply: () => Response) => {
    init = undefined;
    globalThis.fetch = (async (_url: unknown, i?: RequestInit) => { init = i; return reply(); }) as typeof fetch;
    return middleware(new Request('https://ratemyhusky.com/professors/larry-ginsberg', {
      headers: { 'user-agent': 'Googlebot/2.1' },
    }));
  };

  try {
    const moved = await run(() => new Response(null, {
      status: 301, headers: { Location: SURVIVOR, 'cache-control': 'public, max-age=3600' },
    }));
    check('301 passes through', moved?.status === 301);
    check('301 keeps Location', moved?.headers.get('location') === SURVIVOR);
    check('301 keeps cache-control', moved?.headers.get('cache-control') === 'public, max-age=3600');
    check('detail fetch uses redirect: manual', init?.redirect === 'manual');
    check('301 varies on User-Agent', moved?.headers.get('vary') === 'User-Agent');

    const ok = await run(() => new Response('<html></html>', { status: 200 }));
    check('200 is prerendered', ok?.status === 200 && ok.headers.get('x-prerendered') === '1');
    check('200 varies on User-Agent', ok?.headers.get('vary') === 'User-Agent');
    check('200 gets the default cache', ok?.headers.get('cache-control') === 'public, max-age=3600, s-maxage=86400');

    const gone = await run(() => new Response('<html>nope</html>', { status: 404 }));
    check('404 snapshot is prerendered', gone?.status === 404 && gone.headers.get('x-prerendered') === '1');
    check('404 snapshot is not cached', gone?.headers.get('cache-control') === 'no-store');
    const goneCached = await run(() => new Response('x', { status: 404, headers: { 'cache-control': 'max-age=60' } }));
    check('404 keeps a Cache-Control the origin set', goneCached?.headers.get('cache-control') === 'max-age=60');

    const warned: unknown[][] = [];
    const realWarn = console.warn;
    console.warn = (...a: unknown[]) => { warned.push(a); };
    const hop = await run(() => new Response(null, { status: 302, headers: { Location: 'https://old.test/' } }));
    const hopHome = await (async () => {
      globalThis.fetch = (async () => new Response(null, { status: 302 })) as typeof fetch;
      return middleware(new Request('https://ratemyhusky.com/', { headers: { 'user-agent': 'Googlebot/2.1' } }));
    })();
    console.warn = realWarn;
    check('302 falls back to the SPA', hop === undefined && hopHome === undefined);
    check('an unfollowed 3xx is logged, on both fetch paths', warned.length === 2 && warned[0][0] === 'snapshot redirect');
    const warnedBefore = warned.length;
    console.warn = (...a: unknown[]) => { warned.push(a); };
    await run(() => new Response(null, { status: 301, headers: { Location: SURVIVOR } }));
    console.warn = realWarn;
    check('a 301 to the surviving page is not logged', warned.length === warnedBefore);

    const bad = await run(() => new Response('boom', { status: 502 }));
    check('502 falls back to the SPA', bad === undefined);
  } finally {
    globalThis.fetch = realFetch;
  }

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  selftest().then((code) => process.exit(code));
}
