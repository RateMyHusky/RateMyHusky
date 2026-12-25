export interface Program { name: string; college: string }

// Mirrors student_profile.MAX_PROGRAMS on the backend.
export const MAX_PROGRAMS = 4;
export const OTHER = 'other';
const RESULT_LIMIT = 8;

// Student shorthand, matched as whole query words.
const SHORTHAND = new Map([
  ['cs', ['computer', 'science']],
  ['csba', ['computer', 'science', 'business', 'administration']],
]);

const words = (s: string) => s.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
const byText = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

// "Computer Science, BSCS" -> major "Computer Science", code "BSCS", kind "BS".
const parse = (name: string) => {
  const comma = name.lastIndexOf(', ');
  const code = name.slice(comma + 2);
  const kind = code === 'BACS' ? 'BA' : /^BS(?!N)/.test(code) ? 'BS' : code;
  return { major: name.slice(0, comma), code, kind };
};

export const hasQuery = (query: string): boolean => words(query).length > 0;

// Display text for a catalog name. The catalog name itself is what gets saved.
export function programLabeler(list: Program[]): (name: string) => string {
  const short = (name: string) => { const { major, kind } = parse(name); return `${major} (${kind})`; };
  const counts = new Map<string, number>();
  for (const p of list) counts.set(short(p.name), (counts.get(short(p.name)) ?? 0) + 1);
  return (name) => {
    if (name === OTHER) return 'Not listed';
    const { major, code } = parse(name);
    if (code === 'Minor') return major;
    // Two degrees that would read the same keep their catalog code.
    return (counts.get(short(name)) ?? 0) > 1 ? `${major} (${code})` : short(name);
  };
}

export function searchPrograms(
  list: Program[], query: string, exclude: string[], limit = RESULT_LIMIT,
): { college: string; programs: Program[] }[] {
  const tokens = words(query).flatMap((w) => SHORTHAND.get(w) ?? [w]);
  if (!tokens.length) return [];
  // Rank before the limit: fewest name words (before the comma) that the query doesn't touch first,
  // so "Computer Science, BSCS" beats "Computer Science and Design, BS" whatever its college.
  const extra = (p: Program) => words(p.name.split(',')[0]).filter((w) => !tokens.some((t) => w.startsWith(t))).length;
  const hits = list
    .filter((p) => !exclude.includes(p.name))
    .filter((p) => {
      const w = words(p.name);
      return tokens.every((t) => w.some((x) => x.startsWith(t)));
    })
    .map((p) => ({ p, rank: extra(p), ...parse(p.name) }))
    // The BA goes after the other degrees in the same major.
    .sort((a, b) => a.rank - b.rank || byText(a.major, b.major)
      || Number(a.kind === 'BA') - Number(b.kind === 'BA') || byText(a.p.name, b.p.name))
    .slice(0, limit);
  // Group by college, groups ordered by their best hit (hits are already ranked).
  const groups: { college: string; programs: Program[] }[] = [];
  for (const { p } of hits) {
    const g = groups.find((x) => x.college === p.college);
    if (g) g.programs.push(p);
    else groups.push({ college: p.college, programs: [p] });
  }
  return groups;
}

// Whether searchPrograms left matches out, so the picker can say so.
export const hasMorePrograms = (list: Program[], query: string, exclude: string[], limit = RESULT_LIMIT): boolean =>
  searchPrograms(list, query, exclude, limit + 1).flatMap((g) => g.programs).length > limit;
