// Runnable self-check for recentProfessors (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/recentProfessors.selftest.ts
// Prints PASS/FAIL per check and exits non-zero on any failure.
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';
import { RECENT_KEY, clearRecent, forgetProfessor, loadRecent, recentToRate, rememberProfessor } from './recentProfessors';

function selftest(): number {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };

  const g = globalThis as unknown as { localStorage: unknown };
  let store: Record<string, string> = {};
  g.localStorage = {
    getItem: (k: string) => store[k] ?? null,
    setItem: (k: string, v: string) => { store[k] = v; },
    removeItem: (k: string) => { delete store[k]; },
  };
  const prof = (slug: string) => ({ slug, name: slug.toUpperCase(), department: 'Math' });
  const slugs = () => loadRecent().map((p) => p.slug).join();

  check('nothing stored is an empty list', loadRecent().length === 0);
  for (const s of ['a', 'b', 'c']) rememberProfessor(prof(s));
  check('newest first', slugs() === 'c,b,a');
  rememberProfessor(prof('a'));
  check('a second visit moves up, no duplicate', slugs() === 'a,c,b');
  for (const s of ['d', 'e', 'f', 'g']) rememberProfessor(prof(s));
  check('keeps 6', slugs() === 'g,f,e,d,a,c');
  check('shows 5', recentToRate(loadRecent(), []).map((p) => p.slug).join() === 'g,f,e,d,a');
  check('leaves out rated ones', recentToRate(loadRecent(), ['g', 'e']).map((p) => p.slug).join() === 'f,d,a,c');
  forgetProfessor('e');
  check('forgetProfessor drops only that one', slugs() === 'g,f,d,a,c');
  clearRecent();
  check('clearRecent empties the list', loadRecent().length === 0);

  rememberProfessor({ ...prof('x'), department: null });
  check('a professor without a department is kept', loadRecent()[0]?.department === null);
  for (const junk of ['{', 'null', '{"slug":"a"}', '[null, 3, {"slug":"a"}, {"slug":1,"name":"A"}]']) {
    store = { [RECENT_KEY]: junk };
    check(`junk is an empty list: ${junk}`, loadRecent().length === 0);
  }
  store = { [RECENT_KEY]: '[{"slug":"a","name":"A","department":{}}]' };
  check('a department that is not text becomes null', loadRecent()[0]?.department === null);

  const refuse = () => { throw new Error('blocked'); };
  g.localStorage = { getItem: refuse, setItem: refuse, removeItem: refuse };
  let threw = false;
  try { rememberProfessor(prof('a')); forgetProfessor('a'); clearRecent(); if (loadRecent().length) threw = true; } catch { threw = true; }
  check('blocked storage never throws', !threw);

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  process.exit(selftest());
}
