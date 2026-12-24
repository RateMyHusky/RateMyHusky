// Runnable self-check for createPoolLoader and shuffle (no unit-test framework is installed).
// Run: cd frontend && npm run test:wheel
// Prints PASS/FAIL per check and exits non-zero on any failure.
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';
import { createPoolLoader, shuffle } from './wheelPool';

async function selftest(): Promise<number> {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };

  let calls = 0;
  const ok = (n: number) => async () => { calls++; return Array.from({ length: n }, (_, i) => i); };
  const fail = async (): Promise<number[]> => { calls++; throw new Error('404'); };

  // 1. Shares one request while in flight, and reuses it after success.
  calls = 0; let load = createPoolLoader(ok(20), 16);
  const [a, b] = await Promise.all([load(), load()]);
  check('one fetch for two concurrent calls', calls === 1 && a === b);
  await load(); check('no refetch after success', calls === 1);

  // 2. A failure is retried on the next call.
  calls = 0; let flaky = true;
  load = createPoolLoader(async () => {
    calls++;
    if (flaky) throw new Error('404');
    return Array.from({ length: 16 }, (_, i) => i);
  }, 16);
  check('first call rejects', await load().then(() => false, () => true));
  flaky = false;
  check('second call refetches and resolves', (await load()).length === 16 && calls === 2);

  // 3. A short pool rejects, and is retried.
  calls = 0; load = createPoolLoader(ok(15), 16);
  check('short pool rejects', await load().then(() => false, () => true));
  await load().catch(() => {}); check('short pool retried', calls === 2);

  // 4. Always failing: each call is a fresh attempt.
  calls = 0; load = createPoolLoader(fail, 16);
  await load().catch(() => {}); await load().catch(() => {});
  check('each failed call retries', calls === 2);

  // 5. shuffle keeps every item, leaves the input alone, and picks each position first about equally.
  const items = Array.from({ length: 64 }, (_, i) => i);
  const once = shuffle(items);
  check('shuffle keeps every item', [...once].sort((x, y) => x - y).every((v, i) => v === i));
  check('shuffle leaves input alone', items.every((v, i) => v === i));
  const firsts = new Array(64).fill(0);
  for (let t = 0; t < 64000; t++) firsts[shuffle(items)[0]]++;
  const chi2 = firsts.reduce((s, n) => s + (n - 1000) ** 2 / 1000, 0);
  // Fair: ~63 (df 63). The old sort-based shuffle scores ~8,700 here.
  check(`first pick is uniform (chi2 ${chi2.toFixed(0)} < 200)`, chi2 < 200);

  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  selftest().then((code) => process.exit(code));
}
