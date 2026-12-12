// Runnable self-check for professorRedirect (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/professorRedirect.selftest.ts
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';
import { professorRedirect } from './professorRedirect';

function selftest(): number {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };

  check('same slug: no redirect', professorRedirect('laurance-ginsberg', 'laurance-ginsberg', '', '') === null);
  check('old slug: survivor path', professorRedirect('larry-ginsberg', 'laurance-ginsberg', '', '') === '/professors/laurance-ginsberg');
  check('keeps ?course= and hash',
    professorRedirect('w-d-kay', 'william-kay', '?course=POLS1150', '#reviews') === '/professors/william-kay?course=POLS1150#reviews');

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  process.exit(selftest());
}
