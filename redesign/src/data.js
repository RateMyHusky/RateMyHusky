import { use } from "react";

const json = async (url) => {
  const r = await fetch(url);
  if (r.status === 404) return null;
  if (!r.ok) throw Error(`${url} ${r.status}`);
  return r.json();
};

// Class departments are often named differently from professor departments, so these go by code.
const BY_CODE = {
  Engineering: "EECE CIVE INFO CSYE GE TELE SUEN ENSY DAMG EMGT MEIE SBSY ENCP OR ENLR DADS ENGR TELR",
  Science: "CHEM ENVR EEMB BINF NETS NNMD INSC MATM EESC CNET BNSC",
  "Health Sciences": "CAEP PHMD SLPA PHTH PHSC HLTH HINF MSCI EXSC PMST PMCL PA",
  CAMD: "ARTG THTR MSCR ARTD MUSI ARTF INAM LARC ARTH GSND AACE EXRE ARTS PREL ARTE EEAM",
  CSSH: "PPUA WMNS INSH AFCS ENGW INTP JPNS CHNS AMSL ASNS LPSC ITLN GRMN JWSS CLTR CRWT PORT DEAF ARAB LACS RSSN HBRW KORE EESH GBST LANG",
  Business: "FINA INNO MISM ENTR EEBA STRT ORGB MGSC",
};
const byCode = Object.fromEntries(
  Object.entries(BY_CODE).flatMap(([c, codes]) => codes.split(" ").map((k) => [k, c])),
);

export const COLLEGES = {
  Khoury: "khoury",
  Engineering: "engineering",
  Business: "business",
  Science: "science",
  CAMD: "camd",
  CSSH: "cssh",
  "Health Sciences": "health",
  "Professional Studies": "professional",
  Law: "law",
};

const PLAIN = { Khoury: "Khoury Computing", CAMD: "Arts, Media & Design", CSSH: "Social Sciences & Humanities" };
export const plain = (college) => PLAIN[college] || college;

export const nf = (n) => (+n || 0).toLocaleString("en-US");
export const f1 = (n) => (n == null ? "–" : (+n).toFixed(1));
export const pct = (n) => (n == null ? "–" : Math.round(n) + "%");
export const code = (c) => c.replace(/^([A-Z]+)(\d)/, "$1 $2");
export const plural = (n, w) => `${nf(n)} ${w}${+n === 1 ? "" : "s"}`;
const year = (term) => +(term || "").slice(-4) || 0;

// Everyone, in one light list. Scores from few ratings are pulled towards the
// average, so a single perfect score can't top the page.
let everyone;
export const loadAll = () =>
  (everyone ??= json("/local/list").then((d) => {
    const by = {};
    const votes = {};
    for (const p of d.pros) {
      const v = (votes[p.d] ??= {});
      v[p.co] = (v[p.co] || 0) + 1;
      by["p:" + p.s] = p;
    }
    // Classes carry only a department. Use the college most of its professors are in.
    for (const c of d.courses) {
      const v = Object.entries(votes[c.d] || {}).sort((a, b) => b[1] - a[1]);
      const guess = v[0]?.[0];
      c.co =
        guess && guess !== "Other"
          ? guess
          : / - CPS/.test(c.d)
            ? "Professional Studies"
            : byCode[c.s.match(/^[A-Z]+/)?.[0]] || "Other";
      c.course = true;
      by["c:" + c.s] = c;
    }
    for (const x of [...d.pros, ...d.courses]) x.to = x.course ? `/class/${x.s}` : `/professor/${x.s}`;
    const rank = (list) => {
      const rated = list.filter((x) => x.r != null);
      const mean = rated.reduce((a, x) => a + x.r, 0) / rated.length;
      for (const x of rated) {
        x.score = (x.r * x.c + mean * 30) / (x.c + 30);
      }
      return rated.sort((a, b) => b.score - a.score);
    };
    const rated = d.pros.filter((p) => p.r != null);
    const mean = rated.reduce((a, p) => a + p.r, 0) / rated.length;
    const pros = rank(d.pros);
    // "Top 3%" of a department, among those with enough ratings, when there are enough to compare.
    const peers = Object.groupBy(pros.filter((p) => p.c >= 10), (p) => p.d);
    for (const list of Object.values(peers))
      if (list.length >= 20) list.forEach((p, i) => { const n = Math.ceil(((i + 1) / list.length) * 100); if (n <= 10) p.top = n; });
    const thirds = (list, k) => {
      const v = list.filter((x) => x.c >= 10 && x[k] != null).map((x) => x[k]).sort((a, b) => a - b);
      return [v[Math.floor(v.length / 3)], v[Math.floor((v.length * 2) / 3)]];
    };
    const courses = rank(d.courses);
    const usual = { pro: { f: thirds(pros, "f"), h: thirds(pros, "h") }, course: { f: thirds(courses, "f"), h: thirds(courses, "h") } };
    return { by, usual, everyone: d.pros, everyClass: d.courses, mean, term: d.term, pros, courses };
  }));
// How a number compares with everyone else's, in thirds.
export const versus = (all, kind, k, n, [low, high]) => (n <= all.usual[kind][k][0] ? low : n >= all.usual[kind][k][1] ? high : "About average");
export const useAll = () => use(loadAll());

const pages = {};
const page = (url) => (pages[url] ??= json(url).catch((e) => {
  delete pages[url];
  throw e;
}));
const profUrl = (s) => `/api/professors/${encodeURIComponent(s)}/full`;
const classUrl = (k) => `/api/courses/${encodeURIComponent(k)}`;
export const useProfessor = (s) => use(page(profUrl(s)));
export const loadProfessor = (s) => page(profUrl(s));
export const loadClass = (k) => page(classUrl(k));
export const useClass = (k) => use(loadClass(k));

// Fetch what an address needs before moving there, so the change is seamless.
export const warm = (to) => {
  const [, kind, arg] = to.split(/[?#]/)[0].split("/");
  if (kind === "professor") return page(profUrl(decodeURIComponent(arg)));
  if (kind === "class") return page(classUrl(decodeURIComponent(arg)));
  return loadAll();
};

export const SORTS = {
  rating: ["Best rated", (p) => -p.score],
  easy: ["Easiest", (p) => p.difficulty ?? 9],
  hours: ["Least work", (p) => p.hoursPerWeek ?? 99],
};

// The professors of a class: "next" is whoever is on the coming schedule, rated or not;
// "recent" taught it lately with enough ratings to compare; "all" is everyone rated.
export function teachers(cls, all, who = "recent") {
  const full = (p) => {
    const x = all.by["p:" + p.slug];
    return {
      ...x, s: p.slug, n: p.name, r: p.rating, c: p.numRatings || 0, h: p.hoursPerWeek, f: p.difficulty,
      d: x?.d || cls.department, x: x?.x ?? 50, y: x?.y ?? 30, to: `/professor/${p.slug}`,
      rating: p.rating, difficulty: p.difficulty, hoursPerWeek: p.hoursPerWeek,
      // Few ratings are pulled towards the average, as in the catalog.
      score: p.rating == null ? 0 : (p.rating * (p.numRatings || 0) + all.mean * 30) / ((p.numRatings || 0) + 30),
      // On a class page, "teaching" means teaching this class.
      nx: x?.nx?.filter((k) => k === cls.code),
    };
  };
  if (who === "next") {
    const rated = new Map(cls.professors.map((p) => [p.slug, p]));
    return Object.values(all.by)
      .filter((x) => !x.course && x.nx?.includes(cls.code))
      .map((x) => full(rated.get(x.s) || { slug: x.s, name: x.n }));
  }
  const rated = cls.professors.filter((p) => p.rating != null);
  if (who === "all") return rated.map(full);
  const lately = rated.filter((p) => year(p.lastTerm) >= 2025);
  const list = lately.length >= 3 ? lately : rated;
  const solid = list.filter((p) => p.numRatings >= 10);
  return (solid.length >= 3 ? solid : list).map(full);
}

// GOATED boards, ranked by the backend. Law and Professional Studies don't have one.
export const loadGoats = (college) =>
  page(`/api/goat-professors?college=${encodeURIComponent(college)}`);

export const TAGS = {
  engaging_lecturer: "Engaging lectures",
  easy_a: "Easy A",
  office_hours_helpful: "Helpful office hours",
  accommodating: "Flexible",
  extra_credit: "Extra credit",
  curved_grading: "Curves grades",
  recorded_lectures: "Recorded lectures",
  participation_grade: "Participation matters",
  group_projects: "Group projects",
  heavy_workload: "Heavy workload",
  hard_exams: "Tough exams",
  pop_quizzes: "Pop quizzes",
};

// Search that forgives nicknames, typos, word order and punctuation.
const NICK = {
  fundies: "fundamentals computer science", "fundies 1": "CS2500", "fundies 2": "CS2510", orgo: "organic chemistry", calc: "calculus",
  algo: "algorithms", algos: "algorithms", ood: "object oriented design", stats: "statistics", stat: "statistics", psych: "psychology",
  econ: "economics", "diff eq": "differential equations", diffeq: "differential equations", "lin alg": "linear algebra", linalg: "linear algebra",
  "gen chem": "general chemistry", dbms: "database management", ai: "artificial intelligence", ml: "machine learning", os: "operating systems", orgbio: "organic biology",
};
const flat = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/['’.]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
const words = (x) => (x.words ??= [...flat(x.n).split(" "), ...(x.course ? [x.s.toLowerCase()] : [])]);
// Letters to change, add, drop or swap to turn a into b; gives up past `max`.
function slips(a, b, max) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let two, one = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(one[j] + 1, row[j - 1] + 1, one[j - 1] + (a[i - 1] !== b[j - 1]));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], two[j - 2] + 1);
    }
    [two, one] = [one, row];
  }
  return one[b.length];
}
const asked = (text) => {
  let q = flat(text).replace(/^(professor|prof|dr) /, "");
  const short = Object.keys(NICK).sort((a, b) => b.length - a.length).find((k) => q === k || q.startsWith(k + " "));
  if (short) q = (NICK[short] + q.slice(short.length)).toLowerCase();
  return q.replace(/^([a-z]{2,5}) (?=\d)/, "$1").split(" ").filter((w) => w && !["and", "the", "of", "to", "for", "in"].includes(w));
};
export function matcher(text) {
  const need = asked(text);
  const exact = (x) => need.every((w) => words(x).some((v) => v.startsWith(w)));
  const near = (x) => need.every((w) => words(x).some((v) => v.startsWith(w) || (w.length > 4 && !/\d/.test(w) && slips(w, v, w.length > 7 ? 2 : 1) <= (w.length > 7 ? 2 : 1))));
  // Only guess at typos when nothing matches as typed.
  return need.length ? (list, strict) => { const hits = list.filter(exact); return hits.length || strict ? hits : list.filter(near); } : () => [];
}

// Professors by name, or by a class they're about to teach. Says which classes it took the words to mean.
export function findPeople(all, text) {
  const match = matcher(text);
  const isCode = /^\s*[a-z]{2,5}\s*\d/i.test(text);
  const of = (classes) => {
    const codes = new Set(classes.map((c) => c.s));
    return { list: all.pros.filter((p) => p.nx?.some((k) => codes.has(k))), classes };
  };
  // "MATH" on its own means the subject, unless it's somebody's actual name.
  const word = flat(text);
  const subject = /^[a-z]{2,5}$/.test(word) && all.everyClass.filter((c) => c.s.toLowerCase().replace(/\d.*/, "") === word);
  if (subject?.length && !all.pros.some((p) => words(p).includes(word))) return of(subject);
  if (!isCode) {
    const names = match(all.pros, true);
    if (names.length) return { list: names };
  }
  const classes = match(all.everyClass, true);
  if (classes.length) return of(classes);
  const near = isCode ? [] : match(all.pros);
  return near.length ? { list: near } : of(match(all.everyClass));
}

export const find = (all, text, { only, n = 7 } = {}) => {
  if (!text.trim()) return [];
  const match = matcher(text);
  const most = (a, b) => (b.c || 0) - (a.c || 0);
  const courses = only === "pros" ? [] : match(all.everyClass).sort(most);
  if (only === "courses") return courses.slice(0, n);
  const pros = match(all.everyone).sort(most);
  if (only === "pros") return pros.slice(0, n);
  const p = pros.slice(0, Math.max(n - courses.length, 4));
  return [...p, ...courses.slice(0, n - p.length)];
};
