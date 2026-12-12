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

    const ok = await run(() => new Response('<html></html>', { status: 200 }));
    check('200 is prerendered', ok?.status === 200 && ok.headers.get('x-prerendered') === '1');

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
