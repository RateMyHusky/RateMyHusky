import { useEffect, useState } from "react";
import { Plus, Trophy, X } from "@phosphor-icons/react";
import { coming } from "./Home";
import { code, f1, loadClass, nf, pct, teachers, useAll } from "./data";
import { Bars, Face, Finder, Go, MAX, Segments, Title, comparingFor, pick, usePicked } from "./ui";

const LINES = [
  ["Rating", "r", f1, 1],
  ["Hours a week", "h", f1, -1],
  ["Difficulty", "f", f1, -1],
  ["Would take again", "w", pct, 1],
  ["Number of ratings", "c", nf, 0],
];

const MIN = 10;
// What counts as a real difference, not noise, and how to say it.
const GAPS = {
  r: [0.15, (a, b) => `a higher rating (${f1(a)} against ${f1(b)})`],
  w: [10, (a, b) => `more students who’d take them again (${pct(a)} against ${pct(b)})`],
  h: [1, (a, b) => `fewer hours (${f1(a)} against ${f1(b)} a week)`],
  f: [0.3, (a, b) => `an easier class (${f1(a)} against ${f1(b)} difficulty)`],
};
const edges = (a, b) =>
  LINES.filter(([, k, , way]) => way && a[k] != null && b[k] != null && (a[k] - b[k]) * way >= GAPS[k][0]).map(([, k]) => GAPS[k][1](a[k], b[k]));
const said = (l) => (l.length > 1 ? `${l.slice(0, -1).join(", ")} and ${l.at(-1)}` : l[0]);

export default function Compare() {
  const all = useAll();
  const picked = usePicked().map((s) => all.by["p:" + s]).filter(Boolean);
  const cls = comparingFor.get();
  const [inClass, setInClass] = useState(null);
  const [scope, setScope] = useState("class");
  useEffect(() => {
    let live = true;
    if (cls) loadClass(cls).then((d) => live && d && setInClass(new Map(teachers(d, all, "all").map((p) => [p.s, p])))).catch(() => {});
    return () => (live = false);
  }, [cls, all]);
  // Class scores only make sense if everyone here teaches it.
  const fits = inClass && picked.length > 0 && picked.every((p) => inClass.has(p.s) || p.nx?.includes(cls));
  const narrow = fits && scope === "class";
  const none = { r: null, c: 0, h: null, f: null, g: null, score: null };
  const list = narrow ? picked.map((p) => ({ ...p, ...(inClass.get(p.s) || none), w: p.w, g: null })) : picked;
  // Judged on what's shown, so two professors who both read 4.9 tie.
  const best = (k, show, way) => {
    const v = list.filter((p) => k === "c" || p.c >= MIN).map((p) => p[k]).filter((n) => n != null);
    if (!way || v.length < 2) return null;
    const top = show(way > 0 ? Math.max(...v) : Math.min(...v));
    return v.every((n) => show(n) === top) ? null : top;
  };
  // Fewer than ten ratings is shown but never recommended.
  const solid = list.filter((p) => p.c >= MIN && p.score != null);
  const [first, second] = solid.toSorted((a, b) => b.score - a.score);
  const pros = second && edges(first, second), cons = second && edges(second, first);
  // A small lead in rating doesn't outweigh something clearly worse, least of all far fewer students who'd come back.
  const lead = second && first.score - second.score;
  const split = second && ((lead < 0.15 && cons.length > 0) || (lead < 0.4 && second.w - first.w >= 25 && first.w != null));
  return (
    <main className="wrap compare">
      <Title>Compare</Title>
      <div className="head">
        <h1 className="duo-title">Compare. <span>Up to three, side by side.</span></h1>
        {fits && <Segments label="Which scores" value={scope} set={setScope} options={[["class", `In ${code(cls)}`], ["all", "All their classes"]]} />}
      </div>
      {list.length > 1 && (
        <section className="pick-one tint" key={list.map((p) => p.s).join() + narrow} aria-live="polite">
          {split ? (
            <div>
              <small>{narrow ? `For ${code(cls)}` : "Across all their classes"}</small>
              <h2>It depends on what matters to you</h2>
              {pros.length > 0 ? <p><b>{first.n}</b> has {said(pros)}.</p> : <p><b>{first.n}</b> is rated about the same ({f1(first.r)}).</p>}
              <p><b>{second.n}</b> has {said(cons)}.</p>
            </div>
          ) : second ? (
            <>
              <Face p={first} />
              <div>
                <small><Trophy weight="fill" /> {narrow ? `We’d take, for ${code(cls)}` : "We’d take"}</small>
                <h2>{first.n}</h2>
                <p>
                  {pros.length > 0 ? `Compared with ${second.n}: ${said(pros)}.` : `Only just ahead of ${second.n}, so either is a good choice.`}
                  {cons.length > 0 && ` But ${second.n} has ${said(cons)}.`}
                </p>
              </div>
              <Go className="btn red" to={`/professor/${first.s}`}>See their page</Go>
            </>
          ) : (
            <p>Not enough ratings to recommend one{narrow && ` for ${code(cls)}`}. A professor needs at least {MIN}.{narrow && " Try the scores for all their classes."}</p>
          )}
        </section>
      )}
      <div className="cols">
        {list.map((p) => (
          <article key={p.s} data-thin={p.c < MIN} data-pick={second && !split && p === first}>
            <button type="button" className="remove" aria-label={`Remove ${p.n}`} onClick={() => pick(p.s)}><X weight="bold" /></button>
            <Go to={`/professor/${p.s}`}>
              <Face p={p} big />
              <h2>{p.n}</h2>
            </Go>
            <small>{p.d}{p.c < MIN && ` · too few ratings to judge`}</small>
            <dl>
              {LINES.map(([name, k, show, way]) => (
                <div key={k}>
                  <dt>{name}{k === "f" && " (5 is hardest)"}{k === "w" && narrow && " (all classes)"}</dt>
                  <dd data-best={p.c >= MIN && p[k] != null && show(p[k]) === best(k, show, way)}>{show(p[k])}</dd>
                </div>
              ))}
            </dl>
            {p.g ? <Bars g={p.g} /> : <span />}
          </article>
        ))}
        {list.length < MAX && (
          <div className="add">
            <Plus />
            <h2>{list.length ? "Add another professor" : "Pick up to three professors"}</h2>
            {!list.length && (
              <div className="starts">
                <small>Or start with a class</small>
                {["CS3000", "PHYS1151", "FINA3303", "PSYC1101"].map((k) => [k, (coming(all).get(k) || []).slice(0, 3)]).filter(([, l]) => l.length > 1).map(([k, l]) => (
                  <button key={k} type="button" onClick={() => (comparingFor.set(k), l.forEach((p) => pick(p.s)))}>
                    <span className="faces">{l.map((p) => <Face key={p.s} p={p} />)}</span>{code(k)} professors
                  </button>
                ))}
              </div>
            )}
            <Finder label="Find a professor" placeholder="Search by name" only="pros" onPick={(x) => picked.includes(x) || pick(x.s)} />
          </div>
        )}
      </div>
    </main>
  );
}
