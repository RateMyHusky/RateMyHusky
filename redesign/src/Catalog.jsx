import { useDeferredValue, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Rows, SquaresFour, X } from "@phosphor-icons/react";
import { motion } from "motion/react";
import { Place, Score, Teaches, count } from "./look";
import { COLLEGES, TAGS, code, findPeople, matcher, plain, f1, nf, pct, useAll } from "./data";
import { Card, Checks, Face, Go, Pages, Rise, SaveButton, Select, Title, useSaved, useSavedClasses } from "./ui";
import { askSignIn, useUser } from "./account";
import { ClassCard, ClassRow } from "./Home";

export function Colleges({ value, set, any, every }) {
  const list = Object.keys(COLLEGES);
  return (
    <div className="colleges" role="group" aria-label="College">
      {(every ? ["", ...list] : list).map((c) => (
        <button key={c} type="button" aria-pressed={c === value} onClick={() => set(any && c === value ? "" : c)}>
          <span>{plain(c) || "All"}</span>
          {c === value && <motion.i layoutId="college" transition={{ type: "spring", stiffness: 480, damping: 40 }} />}
        </button>
      ))}
    </div>
  );
}

const SORTS = [
  ["best", "Highest rated", (a, b) => b.score - a.score],
  ["most", "Most ratings", (a, b) => b.c - a.c],
  ["easy", "Easiest", (a, b) => (a.f ?? 9) - (b.f ?? 9)],
  ["hours", "Fewest hours", (a, b) => (a.h ?? 99) - (b.h ?? 99)],
  ["name", "Name", (a, b) => a.n.localeCompare(b.n)],
];
const CHIPS = [
  ["next", "", (x) => (x.course ? x.nx : x.nx.length > 0)],
  ["top", "Rated 4.5 or higher", (x) => x.r >= 4.5],
  ["light", "Under 4 hours a week", (x) => x.h != null && x.h < 4],
  ["easy", "Easier than most", (x, all) => x.f != null && x.f <= all.usual[x.course ? "course" : "pro"].f[0]],
  ["again", "90%+ would take again", (x) => x.w >= 90],
  ["many", "100+ ratings", (x) => x.c >= 100],
];
const FIRST = ["next", "top", "light"];
const PER = { pros: 30, courses: 24 };

export default function Catalog({ kind }) {
  const all = useAll();
  const pros = kind === "pros";
  const [params, setParams] = useSearchParams();
  const get = (k) => params.get(k) || "";
  const set = (k, v) =>
    setParams((p) => {
      v ? p.set(k, v) : p.delete(k);
      if (k === "college") p.delete("dep");
      if (k !== "page" && k !== "view") p.delete("page");
      return p;
    }, { replace: true });
  const college = get("college"),
    dep = get("dep"),
    sort = SORTS.find((s) => s[0] === get("sort")) || SORTS[pros ? 0 : 1],
    q = useDeferredValue(get("q").trim().toLowerCase()),
    chips = CHIPS.filter((c) => pros || c[0] !== "again"),
    on = chips.filter((c) => get(c[0])),
    style = get("style").split(",").filter((t) => TAGS[t]);
  const [open, setOpen] = useState(() => style.length > 0 || on.some((c) => !FIRST.includes(c[0])));
  const more = open;
  const base = all[kind];
  const found = useMemo(() => (!q ? { list: base } : pros ? findPeople(all, q) : { list: matcher(q)(base) }), [base, q]);
  const wanted = useMemo(() => found.classes && new Set(found.classes.map((c) => c.s)), [found]);
  const list = useMemo(
    () =>
      [...found.list]
        .filter(
          (x) =>
            (!college || x.co === college) &&
            (!dep || x.d === dep) &&
            on.every((c) => c[2](x, all)) &&
            style.every((t) => x.t?.includes(t)) &&
            // Sorting by ease or hours only means something with enough ratings.
            (!["easy", "hours"].includes(sort[0]) || x.c >= 20),
        )
        .sort(sort[2]),
    [found, params],
  );
  const deps = useMemo(
    () => [["all", "Any department"], ...[...new Set(base.filter((x) => !college || x.co === college).map((x) => x.d))].filter(Boolean).sort().map((d) => [d, d])],
    [base, college],
  );
  const pages = Math.ceil(list.length / PER[kind]);
  const at = Math.min(Math.max(+get("page") || 1, 1), pages || 1);
  const shown = list.slice((at - 1) * PER[kind], at * PER[kind]);
  const rows = pros && get("view") === "list";

  const search = (
          <label className="search-in">
            <input type="search" aria-label={pros ? "Search by name or class" : "Search by name or code"} placeholder={pros ? "Name or class code" : "Name or code"} value={get("q")} onChange={(e) => set("q", e.target.value)} />
          </label>
  );
  const order = (<>
          <Select label="Sort by" value={sort[0]} set={(v) => set("sort", v === (pros ? "best" : "most") ? "" : v)} options={SORTS} />
          {pros && (
            <div className="views">
              <button type="button" aria-label="Grid" aria-pressed={!rows} onClick={() => set("view", "")}><SquaresFour weight={rows ? "regular" : "fill"} /> Photos</button>
              <button type="button" aria-label="List" aria-pressed={rows} onClick={() => set("view", "list")}><Rows weight={rows ? "fill" : "regular"} /> List</button>
            </div>
          )}
  </>);
  return (
    <main className="catalog">
      <Title>{pros ? "Professors" : "Classes"}</Title>
      <div className="filters">
        <div className="wrap">
          <div className="find"><h1 className="duo-title">{pros ? "Professors" : "Classes"} <small aria-live="polite">{nf(list.length)}{list.length !== base.length && ` of ${nf(base.length)}`}</small></h1><div className="order">{search}{order}</div></div>
          <Colleges any value={college} set={(c) => set("college", c)} />
          <div className="chips">
            <Select label="Department" value={dep || "all"} set={(v) => set("dep", v === "all" ? "" : v)} options={deps} />
            {more && pros && <Checks label="Teaching style" value={style} set={(v) => set("style", v.join(","))} options={Object.entries(TAGS)} />}
            {chips.filter((c) => more || FIRST.includes(c[0])).map(([k, name]) => (
              <button key={k} type="button" className={k === "next" ? "chip main-chip" : "chip"} aria-pressed={!!get(k)} onClick={() => set(k, get(k) ? "" : "1")}>
                {k === "next" ? <span className="next">{pros ? "Teaching" : "Offered"} {all.term}</span> : name}
              </button>
            ))}
            <button type="button" className="chip more-chip" aria-expanded={more} onClick={() => setOpen(!more)}>{more ? "Fewer filters" : "More filters"}</button>
            {(on.length > 0 || style.length > 0 || dep || college || q) && (
              <button type="button" className="clear" onClick={() => setParams({}, { replace: true })}>Clear all</button>
            )}
          </div>
        </div>
      </div>
      <div className="wrap">
        {found.classes?.length > 0 && (
          <p className="meant">
            {found.classes.length === 1 ? (
              <>{found.list.length ? "Teaching" : "Nobody is listed yet for"} <b>{code(found.classes[0].s)} {found.classes[0].n}</b> in {all.term}. <Go to={found.classes[0].to}>{found.list.length ? "Compare their ratings for this class" : "See who has taught it"}</Go></>
            ) : (
              <>
                {found.list.length ? "Teaching a class that matches" : "Nobody is listed yet for"} <b>“{get("q").trim()}”</b> in {all.term}.
                {!found.list.length && found.classes.slice(0, 3).map((c) => <Go key={c.s} to={c.to}>{code(c.s)} {c.n}</Go>)}
              </>
            )}
          </p>
        )}
        {!list.length && found.classes?.length && !found.list.length ? null : !list.length ? (
          <div className="none">
            <h2>No exact matches</h2>
            <p>Try removing a filter or two.</p>
            <button type="button" className="btn" onClick={() => setParams({}, { replace: true })}><X /> Clear all filters</button>
          </div>
        ) : rows ? (
          <div className="list">{shown.map((p, i) => <Rise key={p.s} i={i}><Row p={p} /></Rise>)}</div>
        ) : pros ? (
          <div className="grid">{shown.map((p, i) => <Card key={p.s} p={p} i={i} first={wanted} />)}</div>
        ) : (
          <div className="classes large">{shown.map((c, i) => <Rise key={c.s} i={i % 4}><ClassCard c={c} all={all} next /></Rise>)}</div>
        )}
        <Pages n={pages} at={at} set={(n) => (set("page", n > 1 ? String(n) : ""), scrollTo({ top: 0 }))} />
      </div>
    </main>
  );
}

const Row = ({ p }) => (
  <article className="row">
    <Go to={p.to}>
      <Face p={p} />
      <span className="who">
        <b>{p.n}</b>
        <Place p={p} />
        <Teaches p={p} n={4} />
      </span>
      <span className="fact"><b>{f1(p.h)}</b><small>hours a week</small></span>
      <span className="fact"><b>{f1(p.f)}</b><small>difficulty</small></span>
      <span className="fact"><b>{pct(p.w)}</b><small>would take again</small></span>
      <span className="score"><Score r={p.r} c={p.c} /><small>{count(p.c)}</small></span>
    </Go>
    <SaveButton p={p} className="flat" />
  </article>
);

export function Saved() {
  const all = useAll();
  const user = useUser();
  const pros = useSaved()
    .map((s) => all.by["p:" + s])
    .filter(Boolean)
    .map((p) => ({ ...p, to: p.to || `/professor/${p.s}` }));
  const classes = useSavedClasses()
    .map((k) => all.by["c:" + k])
    .filter(Boolean)
    .map((c) => ({ ...c, to: c.to || `/class/${c.s}` }));
  return (
    <main className="wrap saved">
      <Title>Saved</Title>
      <div className="head"><h1>Saved</h1></div>
      {!user && (
        <p className="sub">
          Kept in this browser. <button type="button" className="link" onClick={() => askSignIn()}>Sign in</button> to keep them on your account.
        </p>
      )}
      {pros.length > 0 && (
        <>
          <div className="head"><h2>Professors</h2></div>
          <div className="grid">{pros.map((p, i) => <Card key={p.s} p={p} i={i} />)}</div>
        </>
      )}
      {classes.length > 0 && (
        <>
          <div className="head"><h2>Classes</h2></div>
          <div className="class-list">{classes.map((c, i) => <Rise key={c.s} i={i % 4}><ClassRow c={c} all={all} /></Rise>)}</div>
        </>
      )}
      {!pros.length && !classes.length && (
        <div className="none">
          <p>Tap the heart on a professor, or Save on a class, to keep it here.</p>
          <Go className="btn red" to="/professors">Browse professors</Go>
        </div>
      )}
      {!pros.length && !classes.length && (
        <>
          <div className="head"><h2 className="duo-title">Not sure where to start? <span>Students love these.</span></h2></div>
          <div className="grid">{all.pros.filter((p) => p.img).slice(0, 5).map((p, i) => <Card key={p.s} p={p} i={i} />)}</div>
        </>
      )}
    </main>
  );
}
