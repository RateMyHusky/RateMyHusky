// Runnable self-check for commentBlock (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/pages/rate/commentBlock.selftest.ts
// Prints PASS/FAIL per check and exits non-zero on any failure.
import { argv } from 'node:process';
import { fileURLToPath } from 'node:url';
import { blockHint, blockReason, firstMatchRange, highlightParts } from './commentBlock';

function selftest(): number {
  const fails: string[] = [];
  const check = (label: string, cond: boolean) => {
    if (!cond) fails.push(label);
    console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
  };
  const same = (x: unknown, y: unknown) => JSON.stringify(x) === JSON.stringify(y);
  const join = (c: string, m: string[]) => highlightParts(c, m).map((p) => p.text).join('');

  check('plain comment is one part', same(highlightParts('hi there', []), [{ text: 'hi there', hit: false }]));
  check('single match split', same(highlightParts('mail a@b.com now', ['a@b.com']),
    [{ text: 'mail ', hit: false }, { text: 'a@b.com', hit: true }, { text: ' now', hit: false }]));
  check('every occurrence hit', highlightParts('a@b.com and a@b.com', ['a@b.com']).filter((p) => p.hit).length === 2);
  check('emoji before match', same(highlightParts('🔥🔥 a@b.com', ['a@b.com']).find((p) => p.hit)?.text, 'a@b.com'));
  check('accents before match', same(highlightParts('café résumé a@b.com', ['a@b.com']),
    [{ text: 'café résumé ', hit: false }, { text: 'a@b.com', hit: true }]));
  check('overlap: longer wins, no duplication', join('x https://a.com/b y', ['a.com', 'https://a.com/b']) === 'x https://a.com/b y'
    && highlightParts('x https://a.com/b y', ['a.com', 'https://a.com/b']).filter((p) => p.hit).length === 1);
  check('two matches keep the text whole', join('a@b.com, c@d.org and a@b.com', ['a@b.com', 'c@d.org'])
    === 'a@b.com, c@d.org and a@b.com'
    && highlightParts('a@b.com, c@d.org and a@b.com', ['a@b.com', 'c@d.org']).filter((p) => p.hit).length === 3);
  check('empty match ignored', same(highlightParts('hi', ['']), [{ text: 'hi', hit: false }]));
  check('missing match leaves plain', same(highlightParts('edited text', ['a@b.com']), [{ text: 'edited text', hit: false }]));
  check('range of first hit', same(firstMatchRange('🔥 a@b.com', ['a@b.com']), [3, 10]));
  check('range is the earliest hit, not the first match listed', same(firstMatchRange('c@d.org a@b.com', ['a@b.com', 'c@d.org']), [0, 7]));
  check('range null when missing', firstMatchRange('nothing', ['a@b.com']) === null);
  check('match inside a longer number not hit', highlightParts('call 617-555-0123 or 1617-555-01234', ['617-555-0123'])
    .filter((p) => p.hit).length === 1);
  check('range skips the occurrence inside a longer number', same(firstMatchRange('1617-555-01234 or call 617-555-0123', ['617-555-0123']), [23, 35]));
  check('punctuation beside a match still hit', same(firstMatchRange('(a@b.com).', ['a@b.com']), [1, 8]));
  check('generic reason', blockReason(undefined).startsWith('This comment may break'));
  check('email reason', blockReason('email') === "Comments can't include email addresses, so nobody's contact details end up public. Remove the highlighted part and submit again.");
  check('mash reason', blockReason('mash') === 'The highlighted part looks like random keys. Write a few words about the class instead.');
  check('email hint', blockHint('email') === 'Remove the email address, then submit again.');
  check('generic hint', blockHint(undefined) === 'Edit your comment, then submit again.');

  console.log(fails.length ? `${fails.length} FAIL(s): ` + fails.join(', ') : 'ALL PASS');
  return fails.length ? 1 : 0;
}

if (argv[1] && fileURLToPath(import.meta.url) === argv[1]) {
  process.exit(selftest());
}
