// Runnable self-check for revokeSession (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/signOut.selftest.ts
import assert from 'node:assert/strict';
import { RETRY_WAITS_MS, revokeSession } from './signOut';

type Answer = Response | Error;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

async function run(answers: Answer[], { superseded = () => false, leaving = false } = {}) {
  const sent: RequestInit[] = [];
  const waits: number[] = [];
  globalThis.fetch = (async (_url: string, init: RequestInit) => {
    sent.push(init);
    const a = answers[sent.length - 1];
    assert.ok(a, 'more tries than expected');
    if (a instanceof Error) throw a;
    return a;
  }) as typeof fetch;
  const ok = await revokeSession('/api/auth/logout', 'tok', {
    superseded, onResponse: () => leaving, wait: async (ms) => { waits.push(ms); },
  });
  return { ok, tries: sent.length, waits, sent };
}

const offline = () => new TypeError('Failed to fetch');

let r = await run([json({ ok: true, revoked: true })]);
assert.deepEqual([r.ok, r.tries], [true, 1]);
assert.equal(r.sent[0].keepalive, true);
assert.deepEqual(r.sent[0].headers, { Authorization: 'Bearer tok' });

// a server from before "revoked" existed
assert.equal((await run([json({ ok: true })])).ok, true);

// offline, a 429 and a failed write are each tried again, with the same token
r = await run([offline(), json({ error: 'Rate limit reached' }, 429), json({ ok: true, revoked: true })]);
assert.deepEqual([r.ok, r.tries, r.waits], [true, 3, RETRY_WAITS_MS]);
assert.deepEqual(r.sent[2].headers, { Authorization: 'Bearer tok' });
r = await run([json({ ok: true, revoked: false }), json({ ok: true, revoked: true })]);
assert.deepEqual([r.ok, r.tries], [true, 2]);

// it gives up, and says so
for (const bad of [offline, () => json({}, 429), () => json({ ok: true, revoked: false }), () => new Response('oops')]) {
  r = await run([bad(), bad(), bad()]);
  assert.deepEqual([r.ok, r.tries], [false, 3]);
}

// a sign-in in another tab meanwhile: a retry would end it
r = await run([offline()], { superseded: () => true });
assert.deepEqual([r.ok, r.tries], [false, 1]);

// the maintenance page is taking over
r = await run([json({}, 503)], { leaving: true });
assert.deepEqual([r.ok, r.tries], [true, 1]);

console.log('signOut selftest passed');
