import { describeUnmet, isSatisfied, parsePrerequisites, unmet } from './prerequisites'

let failures = 0
function check(name: string, ok: boolean) {
  if (!ok) {
    failures++
    console.error(`FAIL ${name}`)
  } else console.log(`ok   ${name}`)
}
const have = (...codes: string[]) => new Set(codes)
const parse = (t: string) => parsePrerequisites(t)

check('a lone course', isSatisfied(parse('CS 2510 with a minimum grade of D-')!, have('CS2510')))
check('a lone course, missing', !isSatisfied(parse('CS 2510 with a minimum grade of D-')!, have('CS1800')))
check('and needs both', !isSatisfied(parse('CS 2500 and CS 2501')!, have('CS2500')))
check('and, both held', isSatisfied(parse('CS 2500 and CS 2501')!, have('CS2500', 'CS2501')))
check('or needs one', isSatisfied(parse('MATH 1341 or MATH 1241')!, have('MATH1241')))
check(
  'grouped: (A and B) or C',
  isSatisfied(parse('(CS 2500 with a minimum grade of D- and CS 2501) or CS 2510')!, have('CS2510')),
)
check('and binds tighter than or', !isSatisfied(parse('CS 1 or CS 2000 and CS 2001'.replace('CS 1', 'MATH 1341'))!, have('CS2000')))
check('renumbered course counts', isSatisfied(parse('CS 2510')!, have('CS2100')))
check('consent is not judged', parse('CS 3500 or consent of instructor') === null)
check('standing is not judged', parse('Junior standing and CS 3000') === null)
check('no course codes is not judged', parse('Undergraduate level only') === null)
check('unbalanced parens are not judged', parse('(CS 2500 and CS 2501') === null)
check(
  'unmet names what is missing',
  describeUnmet(unmet(parse('CS 2500 and CS 2501')!, have('CS2500'))) === 'CS 2501',
)
check(
  'unmet or lists the options',
  describeUnmet(unmet(parse('MATH 1341 or MATH 1241')!, have())) === 'MATH 1341 or MATH 1241',
)
check(
  'two terms with grade text and no connector are both required',
  !isSatisfied(parse('CS 2500 Minimum Grade of D- CS 2501 Minimum Grade of D-')!, have('CS2500')),
)

check(
  'a semicolon means and',
  !isSatisfied(parse('(CS 2100 with a minimum grade of D- or CS 2510 with a minimum grade of D-); MATH 1341')!, have('CS2100')),
)
check(
  'a three-digit online code is read',
  isSatisfied(parse('CS 2100 or CIS 201M')!, have('CIS201M')),
)
check(
  'concurrent courses count in the same semester',
  isSatisfied(parse('ENGW 1111 (may be taken concurrently) with a minimum grade of C')!, have(), have('ENGW1111')),
)
check(
  'concurrent courses do not count before they are planned',
  !isSatisfied(parse('ENGW 1111 (may be taken concurrently)')!, have(), have()),
)
check(
  'a non-concurrent course needs an earlier semester',
  !isSatisfied(parse('CS 2510')!, have(), have('CS2510')),
)
check('graduate admission alternative is ignored', parse('ACCT 4501 with a minimum grade of C- or graduate program admission') !== null)

if (failures) process.exit(1)
