// Runnable self-check for programSearch (no unit-test framework is installed).
// Run: cd frontend && npx tsx src/utils/programSearch.selftest.ts
import catalog from '../data/programs.json';
import { hasMorePrograms, hasQuery, programLabeler, searchPrograms } from './programSearch';

const L = [
  { name: 'Computer Science, BSCS', college: 'Khoury' },
  { name: 'Computer Science and Design, BS', college: 'Khoury' },
  { name: 'Computer Engineering, BSCompE', college: 'Engineering' },
  { name: 'Data Science, BS', college: 'Khoury' },
];
const names = (g: ReturnType<typeof searchPrograms>) => g.flatMap((x) => x.programs.map((p) => p.name));

const fails: string[] = [];
const check = (label: string, cond: boolean) => {
  if (!cond) fails.push(label);
  console.log((cond ? 'PASS' : 'FAIL') + ': ' + label);
};

check('blank query', searchPrograms(L, '  ', []).length === 0);
check('prefix tokens', names(searchPrograms(L, 'comp sci', [])).join('|') === 'Computer Science, BSCS|Computer Science and Design, BS');
check('grouped by college, sorted', searchPrograms(L, 'comp', []).map((g) => g.college).join('|') === 'Engineering|Khoury');
check('excluded left out', !names(searchPrograms(L, 'comp', ['Computer Science, BSCS'])).includes('Computer Science, BSCS'));
check('case-insensitive', names(searchPrograms(L, 'DATA', [])).length === 1);
check('limit', names(searchPrograms(L, 'c', [], 2)).length === 2);
check('no mid-word match', searchPrograms(L, 'puter', []).length === 0);

const M = [
  { name: 'Computer Science and Business, BS', college: 'Business' },
  { name: 'Computer Science and Design, BS', college: 'Arts' },
  { name: 'Computer Science and Math, BS', college: 'Science' },
  { name: 'Computer Science, BSCS', college: 'Khoury' },
];
check('common major survives the limit', names(searchPrograms(M, 'computer science', [], 2)).includes('Computer Science, BSCS'));
check('comma query matches', names(searchPrograms(M, 'computer science, bs', [])).includes('Computer Science, BSCS'));

const { majors, minors } = catalog;
const label = programLabeler(majors);
const found = (q: string) => names(searchPrograms(majors, q, []));

check('cs lists the BS, then the BA', found('cs').slice(0, 2).join('|') === 'Computer Science, BSCS|Computer Science, BACS');
check('csba is the combined major', found('csba').join('|') === 'Computer Science and Business Administration, BS');
check('cs business is the combined major', found('cs business').join('|') === 'Computer Science and Business Administration, BS');
check('at most 8 results', found('computer science').length === 8);
check('says when results were cut off', hasMorePrograms(majors, 'cs', []) && !hasMorePrograms(majors, 'cs business', [])
  && !hasMorePrograms(L, 'c', [], 3) && hasMorePrograms(L, 'c', [], 2) && !hasMorePrograms(majors, '', []));
check('punctuation is not a query', !hasQuery(' ?? ') && hasQuery('cs') && found(' ?? ').length === 0);

check('BS and BA labels', label('Computer Science, BSCS') === 'Computer Science (BS)' && label('Computer Science, BACS') === 'Computer Science (BA)');
check('shared label keeps the code', label('Business Administration, BSBA') === 'Business Administration (BSBA)'
  && label('Electrical and Computer Engineering, BSEE') === 'Electrical and Computer Engineering (BSEE)');
check('minor label has no code', programLabeler(minors)(minors[0].name) === minors[0].name.replace(/, Minor$/, ''));
check('other label', label('other') === 'Not listed');
for (const [kind, list] of [['major', majors], ['minor', minors]] as const) {
  const l = programLabeler(list);
  check(`every ${kind} label is unique`, new Set(list.map((p) => l(p.name))).size === list.length);
  check(`every ${kind} is found by its name and its label`, list.every((p) =>
    [p.name, l(p.name)].every((q) => names(searchPrograms(list, q, [])).includes(p.name))));
}

if (fails.length) { console.log(`\n${fails.length} FAILED`); process.exit(1); }
console.log('\nALL PASS');
