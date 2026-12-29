import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { motion } from "motion/react";
import { Check } from "@phosphor-icons/react";
import { Cast, Facts, Header, tint } from "./Fresh";
import { SORTS, code, f1, nf, teachers, useAll, useClass, versus } from "./data";
import { parseNeeds } from "./prereq";
import { Bars, Card, Go, Missing, SaveButton, Segments, Select, Title } from "./ui";

export default function Course() {
  const { code: k } = useParams();
  return <Page key={k} k={k} />;
}

function Page({ k }) {
  const all = useAll();
  const d = useClass(k);
  const groups = useMemo(() => {
    if (!d) return [];
    const next = teachers(d, all, "next"),
      recent = teachers(d, all, "recent"),
      every = teachers(d, all, "all");
    return [
      next.length && ["next", `Teaching ${all.term} (${next.length})`, next],
      recent.length && ["recent", `Taught recently (${recent.length})`, recent],
      every.length > recent.length && ["all", `Everyone (${every.length})`, every],
    ].filter(Boolean);
  }, [d, all]);
  const [who, setWho] = useState(groups[0]?.[0]);
  const [by, setBy] = useState("rating");
  if (!d) return <Missing what="class" />;
  const x = all.by["c:" + d.code] || {};
  const s = d.summary;
  const h = d.history;
  const list = (groups.find((g) => g[0] === who)?.[2] || []).toSorted((a, b) => (a.r == null) - (b.r == null) || SORTS[by][1](a) - SORTS[by][1](b));
  const cast = (groups[0]?.[2] || []).filter((p) => p.img).toSorted((a, b) => b.score - a.score);
  const note = (p) => (by === "easy" && p.f != null ? `${f1(p.f)} difficulty` : null);
  return (
    <main className="wrap page" data-college={tint(x.co)}>
      <Title>{code(d.code)}</Title>
          <Header
            college={x.co}
            art={cast.length ? <Cast list={cast} /> : <strong className="mono">{code(d.code).split(" ")[0]}</strong>}
            over={<>{code(d.code)} · <Go to={`/courses?college=${encodeURIComponent(x.co)}&dep=${encodeURIComponent(d.department)}`}>{d.department}</Go></>}
            title={d.name}
            r={s.rating}
            c={s.numRatings}
          >
            <p className="coming"><span>{x.nx ? `Offered ${all.term}` : h?.lastOffered ? `Last offered ${h.lastOffered}` : ""}</span></p>
            {h?.replacedBy && <Successor verb="Replaced by" to={h.replacedBy} />}
            {h?.replaces && <Successor verb="Replaced" to={h.replaces} />}
            <div className="actions"><SaveButton p={{ s: d.code, n: d.name, course: true }} text /></div>
          </Header>
          <Facts
            list={[
              s.hoursPerWeek != null && ["Hours a week", f1(s.hoursPerWeek), versus(all, "course", "h", s.hoursPerWeek, ["Lighter than most", "Heavier than most"])],
              s.difficulty != null && ["Difficulty", f1(s.difficulty), `${versus(all, "course", "f", s.difficulty, ["Easier than most", "Harder than most"])} (5 is hardest)`],
              h?.typicalClassSize && ["Class size", Math.round(h.typicalClassSize), "Students, typically"],
              groups.length > 0 && ["Professors", (groups.find((g) => g[0] === "next") || groups[0])[2].length, groups[0][0] === "next" ? `Teaching ${all.term}` : "Taught recently"],
            ]}
          />
      {groups.length > 0 && (
        <section>
          <div className="head">
            <h2>Who should you take it with?</h2>
            {groups.length > 1 && <Select label="Which professors" value={who} set={setWho} options={groups} />}
            {list.length > 1 && <Segments label="Sort professors" value={by} set={setBy} options={Object.entries(SORTS).map(([v, [name]]) => [v, name])} />}
          </div>
          <div className="grid">
            {list.map((p, i) => (
              <motion.div key={p.s} layout transition={{ type: "spring", stiffness: 260, damping: 30 }}>
                <Card p={p} note={note(p)} i={i} cls={d.code} />
              </motion.div>
            ))}
          </div>
        </section>
      )}
      <About c={d.catalog} h={h} />
        <div className="pair">
          <section className="slab"><h2>How it’s rated</h2><p className="sub">{nf(s.numRatings)} ratings, all professors</p><Bars g={x.g} /></section>
          <Offered h={h} />
        </div>
    </main>
  );
}

const Successor = ({ verb, to }) => (
  <p className="sub">
    {verb} {to.hasPage ? <Go to={`/class/${to.code}`}>{code(to.code)}{to.name && ` ${to.name}`}</Go> : code(to.code)} in {to.since}
  </p>
);

// "Take one of these", "Take all of these": requirements as steps instead of nested brackets.
function Needs({ text }) {
  const tree = parseNeeds(text);
  if (!tree) return text.replace(/ with a minimum grade of D-/g, "").replace(/ with a minimum grade of ([A-F][+-]?)/g, " ($1 or better)").replace(/\s*;\s*/g, " and ");
  return <div className="needs"><Need n={tree} /></div>;
}
function Leaf({ n, grade }) {
  const { by } = useAll();
  const c = by["c:" + n.name.replace(" ", "")];
  const extra = [n.grade && n.grade !== grade && `${n.grade} or better`, n.level && `${n.level} students`, n.together && "same semester is fine"].filter(Boolean).join(", ");
  return <>{c ? <Go to={`/class/${c.s}`} title={c.n}>{n.name}</Go> : n.name}{extra && <small> ({extra})</small>}</>;
}
function Need({ n }) {
  if (n.name) return <p><Leaf n={n} /></p>;
  const list = n.or || n.and;
  const leaves = list.filter((x) => x.name), groups = list.filter((x) => !x.name);
  // Said once when it's the same for every class in the group.
  const grade = leaves.length > 1 && leaves.every((x) => x.grade === leaves[0].grade) ? leaves[0].grade : undefined;
  return (
    <>
      {leaves.length > 0 && (
        <p>
          {leaves.length > 1 && <b>{n.or ? "One of these" : "All of these"}{grade && `, with a ${grade} or better`}: </b>}
          {leaves.map((x, i) => <span key={x.name + (x.level || "")}>{i > 0 && ", "}<Leaf n={x} grade={grade} /></span>)}
        </p>
      )}
      {groups.map((x, i) => (
        <div key={i} className="need">
          {(i > 0 || leaves.length > 0) && <i>{n.or ? "or" : "and"}</i>}
          <div><Need n={x} /></div>
        </div>
      ))}
    </>
  );
}

function About({ c, h }) {
  const credits = c?.credits?.replace(/ Hours?$/, "") || h?.creditHours;
  if (!c?.description && !c?.prerequisites && !credits) return null;
  return (
    <section className="about-class">
      <h2>About this class</h2>
      {c?.description && <p>{c.description}</p>}
      <dl>
        {credits && <div><dt>Credits</dt><dd>{credits}</dd></div>}
        {c?.nupath?.length > 0 && <div><dt>NUpath requirement it meets</dt><dd>{c.nupath.map((n) => <span key={n} className="tag">{n}</span>)}</dd></div>}
        {c?.prerequisites && <div><dt>Before this class</dt><dd><Needs text={c.prerequisites} /></dd></div>}
        {c?.corequisites && <div><dt>At the same time</dt><dd><Needs text={c.corequisites} /></dd></div>}
      </dl>
    </section>
  );
}

const SEASONS = [["fall", "Fall"], ["spring", "Spring"], ["summer1", "Summer 1"], ["summer2", "Summer 2"], ["summer", "Summer"]];
// Which years it ran. School years are named by the year they end, so fall is the year before.
function Offered({ h }) {
  const o = h?.offeringYears;
  if (!o?.window?.length || SEASONS.every(([k]) => !o[k].length)) return null;
  const fullSummer = o.summer.length && !o.summer1.length && !o.summer2.length;
  const rows = SEASONS.filter(([k]) => (k === "summer" ? o.summer.length : /^summer/.test(k) ? !fullSummer : true));
  return (
    <section className="offered">
      <div className="head"><h2>When it’s offered</h2>{h.pattern && <b>{h.pattern}</b>}</div>
      <div className="seasons">
        {rows.map(([k, name]) => (
          <div key={k}>
            <h3>{name}</h3>
            <ul>
              {o.window.map((y) => {
                const ran = o[k].includes(y);
                return (
                  <li key={y} data-ran={ran} aria-label={`${k === "fall" ? y - 1 : y}: ${ran ? "offered" : y < o.first ? "class didn’t exist yet" : "not offered"}`}>
                    {ran && <Check weight="bold" />}
                    <span>{k === "fall" ? y - 1 : y}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
