import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion, useInView, useScroll, useTransform } from "motion/react";
import { ArrowLeft, ArrowRight, Shuffle } from "@phosphor-icons/react";
import { Place, Score, Teaches, count } from "./look";
import { COLLEGES, code, plain, loadClass, loadProfessor, loadGoats, nf, plural, teachers, useAll } from "./data";
import { Count, Face, Finder, Go, Rise, SaveButton, Segments, Title, useGo } from "./ui";
import { Colleges } from "./Catalog";

// Where each floating portrait sits: left %, top %, size in px, tilt.
const SPOTS = [
  [3, 9, 118, -5], [17, 3, 92, 4], [79, 2, 104, -4], [91, 14, 122, 5],
  [-1.5, 43, 104, 4], [12.500, 34, 134, -3], [82, 35, 138, 3], [95.500, 50, 100, -5],
  [5, 73, 126, 3], [21, 69, 96, -5], [75, 71, 100, 4], [88, 76, 122, -3],
];
const CLASSES = ["CS3000", "FINA3303", "CHEM1161", "GE1501", "PSYC1101", "PHYS1145", "CS1800", "ACCT1201"];

const round = (n) => nf(Math.round(n));

// Springs in, drifts on its own, and slides outward as you scroll away.
function Float({ x, y, size, tilt, i, scroll, children }) {
  const out = useTransform(scroll, [0, 700], [0, x < 50 ? -110 : 110]);
  const up = useTransform(scroll, [0, 700], [0, -30 - size * 0.9]);
  return (
    <motion.div className="float" style={{ left: `${x}%`, top: `${y}%`, width: size, x: out, y: up }}>
      <motion.div
        initial={{ opacity: 0, scale: 0.5, rotate: 0 }}
        animate={{ opacity: 1, scale: 1, rotate: tilt }}
        transition={{ type: "spring", stiffness: 160, damping: 16, delay: 0.1 + i * 0.045 }}
      >
        <div className="bob" style={{ "--t": `${4.5 + (i % 5) * 0.8}s`, animationDelay: `${-i * 1.3}s` }}>{children}</div>
      </motion.div>
    </motion.div>
  );
}

// The best of a college: one leader up front, eight behind, three ways to rank them.
const VIEWS = ["best", "light", "next"];
function Board({ all, college, top, goated }) {
  const [view, setView] = useState("best");
  const mine = all.pros.filter((p) => (!college || p.co === college) && p.c >= 20);
  const lists = { best: top, light: mine.filter((p) => p.r >= 4 && p.h != null && p.h < 4), next: mine.filter((p) => p.nx?.length) };
  const names = { best: goated ? "GOATED" : "Top rated", light: "Light workload", next: `Teaching ${all.term}` };
  const q = [college && `college=${encodeURIComponent(college)}`, { light: "light=1", next: "next=1" }[view]].filter(Boolean).join("&");
  const [first, ...rest] = lists[view].slice(0, 9);
  const about = (p) => (view === "next" ? <Teaches p={p} /> : <small>{count(p.c)}{p.h != null && ` · ${p.h.toFixed(1)} hrs/week`}</small>);
  return (
    <>
      <div className="head">
        <div><h2>The best of {plain(college) || "Northeastern"}</h2><small>{{ best: "Highest rated, where more ratings count for more", light: "Rated 4.0 or higher, under 4 hours a week", next: "The best rated you can register for" }[view]}</small></div>
        <Segments label="Rank by" value={view} set={setView} options={VIEWS.map((v) => [v, names[v]])} />
      </div>
      {first ? (
        <div className="best" key={college + view}>
          <Rise as="article" className="first">
            <Go to={first.to}>
              <Face p={first} big />
              <span className="line"><b>1. {first.n}</b><Score r={first.r} c={first.c} /></span>
              <Place p={first} />
              {about(first)}
            </Go>
            <SaveButton p={first} />
          </Rise>
          <ol start={2}>
            {rest.map((p, n) => (
              <Rise as="li" key={p.s} i={n % 4}>
                <Go to={p.to}>
                  <Face p={p} />
                  <span><b>{n + 2}. {p.n}</b>{about(p)}</span>
                  <Score r={p.r} c={p.c} />
                </Go>
              </Rise>
            ))}
          </ol>
        </div>
      ) : <p className="sub">Nobody fits this in {plain(college)} yet.</p>}
      <Go className="btn" to={`/professors${q && `?${q}`}`}>See all</Go>
    </>
  );
}

// Opens a review with its first sentence or two, word for word. Skips ones that say little or run long.
const WARM = /\b(best|amazing|great|love|loved|favorite|helpful|engaging|incredible|excellent|fantastic|wonderful|awesome|cares|passionate|clear)\b/i;
const COOL = /\b(but|however|although|harsh\w*|hard|boring|unfortunately|worst|bad|except|difficult|confusing|so far)\b/i;
function opening(d) {
  const good = (d.sources?.rmp?.reviews || []).filter((r) => r.quality >= 4 && r.comment);
  for (const r of good) {
    const parts = r.comment.replace(/\s+/g, " ").trim().match(/[^.!?]+[.!?]+(?=\s|$)/g) || [];
    let text = "";
    for (const p of parts) {
      if ((text + p).trim().length > 125) break;
      text += p;
      if (text.length >= 80) break;
    }
    text = text.trim();
    if (text.length >= 50 && /^[A-Z]/.test(text) && WARM.test(text) && !COOL.test(text) && !/&\w+;|[A-Z]{5,}/.test(text)) return { text, course: r.courseCode || r.course };
  }
}

// One student, one professor, said large. Skips faces already on the page.
function Voices({ all, used }) {
  const [list, setList] = useState([]);
  const [n, setN] = useState(0);
  const queue = useRef(null);
  const more = async () => {
    // One per department, fetched only when it's about to be read.
    const seen = new Set();
    queue.current ??= all.pros.filter((p) => p.img && p.c >= 100 && !used.has(p.s) && !seen.has(p.d) && seen.add(p.d)).slice(0, 14);
    while (queue.current.length) {
      const p = queue.current.shift();
      const q = opening((await loadProfessor(p.s).catch(() => null)) || {});
      if (q?.text.length >= 60) return setList((l) => (l.some((x) => x.p.s === p.s) ? l : [...l, { p, q }]));
    }
  };
  const box = useRef(null);
  const near = useInView(box, { once: true, margin: "500px" });
  useEffect(() => void (near && more()), [near]);
  const v = list[n];
  const move = async (by) => {
    if (by > 0 && n === list.length - 1 && list.length < 6) await more();
    setList((l) => (setN((n + by + l.length) % l.length), l));
  };
  return (
    <div ref={box} className="voice tint" data-college={v ? COLLEGES[v.p.co] : undefined} aria-label="What students say">
      {v && (
        <>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={v.p.s} className="turned" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }} transition={{ duration: 0.22 }}>
              <Go to={v.p.to} className="shot" tabIndex={-1} aria-hidden="true"><Face p={v.p} big /></Go>
              <div>
                <q>{v.q.text}</q>
                <p><Go to={v.p.to}><b>{v.p.n}</b></Go> {v.p.r.toFixed(1)} from {plural(v.p.c, "rating")}</p>
                <small>{/^[A-Z]{2,4}\d{4}$/.test(v.q.course) ? `${code(v.q.course)} student` : v.p.d}, on RateMyProfessors</small>
              </div>
            </motion.div>
          </AnimatePresence>
          <div className="flip">
            <button type="button" aria-label="Previous quote" onClick={() => move(-1)}><ArrowLeft /></button>
            <button type="button" aria-label="Next quote" onClick={() => move(1)}><ArrowRight /></button>
          </div>
        </>
      )}
    </div>
  );
}

const HEADLINE = ["Find ", "the ", "profs ", "worth ", "waking ", "up ", "for"];

export default function Home() {
  const all = useAll();
  const go = useGo();
  const { scrollY } = useScroll();
  const [college, choose] = useState(() => localStorage.getItem("rmhCollege") || "");
  const setCollege = (c) => (choose(c), localStorage.setItem("rmhCollege", c));
  const photos = useMemo(() => all.pros.filter((p) => p.img), [all]);
  // One well-loved professor per department, so the page shows the whole university.
  const floating = useMemo(() => {
    const seen = new Set();
    // The overall top ten lead the board below, so the hero leaves them out.
    const lead = new Set(all.pros.slice(0, 10));
    return photos.filter((p) => p.c >= 150 && !lead.has(p) && !seen.has(p.d) && seen.add(p.d)).slice(0, SPOTS.length);
  }, [photos]);
  // The hero's faces, and each college's very best, who lead the boards.
  const used = useMemo(() => {
    const seen = {};
    return new Set([...floating, ...all.pros.filter((p) => (seen[p.co] = (seen[p.co] || 0) + 1) <= 5)].map((p) => p.s));
  }, [all, floating]);
  const [boards, setBoards] = useState({});
  useEffect(() => {
    if (!college) return;
    let live = true;
    loadGoats(college)
      .then((list) => live && setBoards((b) => ({ ...b, [college]: list || [] })))
      .catch(() => live && setBoards((b) => ({ ...b, [college]: [] })));
    return () => (live = false);
  }, [college]);
  const goats = (boards[college] || []).map((g) => all.by["p:" + g.slug]).filter((p) => p?.r != null);
  const top = !college ? all.pros.filter((p) => p.c >= 20).slice(0, 10) : goats.length ? goats : boards[college] ? all.pros.filter((p) => p.co === college && p.c >= 20).slice(0, 10) : [];
  return (
    <main className="home">
      <Title />
      <section className="hero">
        {floating.map((p, i) => {
          const [x, y, size, tilt] = SPOTS[i];
          return (
            <Float key={p.s} x={x} y={y} size={size} tilt={tilt} i={i} scroll={scrollY}>
              <Go to={p.to} aria-label={`${p.n}, ${p.r.toFixed(1)} out of 5`}>
                <Face p={p} big />
                <Score r={p.r} c={p.c} />
              </Go>
            </Float>
          );
        })}
        <div className="pitch">
          <h1 aria-label={HEADLINE.join("")}>
            {HEADLINE.map((w, i) => (
              <motion.span key={w} aria-hidden="true" initial={{ opacity: 0, y: 34 }} animate={{ opacity: 1, y: 0 }} transition={{ type: "spring", stiffness: 190, damping: 22, delay: 0.08 + i * 0.07 }}>
                {w}
              </motion.span>
            ))}
          </h1>
          <p><Count n={all.pros.length} show={round} /> professors and <Count n={all.courses.length} show={round} /> classes, rated by Northeastern students.</p>
          <Finder big label="Search professors and classes" placeholder="Try Algorithms, or a name" onPick={(x) => go(x.to)} />
          <Go className="btn plain try-luck" to="/lucky"><Shuffle /> Feeling lucky</Go>
        </div>
      </section>

      <section className="wrap band">
        <Colleges value={college} set={setCollege} every />
        <Board all={all} college={college} top={top} goated={!!college && (goats.length > 0 || !boards[college])} />
      </section>

      <section className="wrap">
        <Voices all={all} used={used} />
      </section>

      <section className="wrap">
        <div className="head">
          <h2 className="duo-title">Popular classes</h2>
          <Go to="/courses">Show all</Go>
        </div>
        <div className="classes">
          {CLASSES.map((k) => all.by["c:" + k]).filter(Boolean).map((c, i) => <Rise key={c.s} i={i % 4}><ClassCard c={c} all={all} /></Rise>)}
        </div>
      </section>

      <section className="wrap">
        <div className="campus">
          <img src="/campus/west-village.jpg" alt="Brick paths and fall trees between the glass buildings of West Village" loading="lazy" />
          <div>
            <h2>Just finished a class?</h2>
            <p>Tell the next student what it was really like. It takes about a minute, and your name is never shown.</p>
            <Go className="btn red" to="/rate">Rate a professor</Go>
          </div>
          <small>Photo: <a href="https://commons.wikimedia.org/wiki/File:Northeastern_University_in_fall_2021.jpg" target="_blank" rel="noreferrer">Sdkb</a>, <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">CC BY-SA 4.0</a>, cropped</small>
        </div>
      </section>
    </main>
  );
}

// Professors with a photo by the class they teach next, best first.
let casts;
export const coming = (all) => {
  if (casts) return casts;
  casts = new Map();
  for (const p of all.pros) if (p.img) for (const k of p.nx || []) casts.has(k) ? casts.get(k).push(p) : casts.set(k, [p]);
  return casts;
};

// A class as a cover made of the people who teach it. With `next`, whoever is teaching next, which
// needs no request; only classes without anyone coming up are looked up, once they're near the screen.
export function ClassCard({ c, all, next }) {
  const soon = next ? (coming(all).get(c.s) || []).slice(0, 3) : [];
  const [who, setWho] = useState(soon);
  const box = useRef(null);
  const near = useInView(box, { once: true, margin: "300px" });
  useEffect(() => {
    if (soon.length || !near) return;
    let live = true;
    loadClass(c.s)
      .then((d) => live && d && setWho(teachers(d, all, "recent").filter((p) => p.img).sort((a, b) => b.r - a.r).slice(0, 3)))
      .catch(() => {});
    return () => (live = false);
  }, [c.s, near]);
  return (
    <Go className="class-tile" to={c.to}>
      <span ref={box} className="cover" data-college={COLLEGES[c.co] || "other"} data-n={who.length}>
        <span className="cast">{who.map((p) => <Face key={p.s} p={p} />)}</span>
        <strong>{code(c.s)}</strong>
      </span>
      <span className="line"><b>{c.n}</b><Score r={c.r} c={c.c} /></span>
      <small>{count(c.c)}{c.h != null && ` · ${c.h.toFixed(1)} hrs/week`}</small>
    </Go>
  );
}

// A class in a list: code, name, who teaches it next, and the score.
export function ClassRow({ c, all }) {
  const cast = (coming(all).get(c.s) || []).slice(0, 3);
  const [, dept, num] = c.s.match(/^([A-Z]+)(.*)$/) || [];
  return (
    <Go className="class-row" to={c.to}>
      <span className="code tint" data-college={COLLEGES[c.co] || "other"}><b>{dept}</b>{num}</span>
      <span className="who"><b>{c.n}</b><small>{count(c.c)}{c.h != null && ` · ${c.h.toFixed(1)} hrs/week`}</small></span>
      <span className="faces">{cast.map((p) => <Face key={p.s} p={p} />)}</span>
      {c.r == null ? <small>No ratings</small> : <Score r={c.r} c={c.c} />}
    </Go>
  );
}
