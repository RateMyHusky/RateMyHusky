import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { Trophy } from "@phosphor-icons/react";
import { Score } from "./look";
import { Coming, Facts, Header, tint } from "./Fresh";
import { api, askSignIn, openFeedback, useUser } from "./account";
import { TAGS, versus, code, f1, nf, pct, plural, useAll, useProfessor } from "./data";
import { Bars, CompareButton, Face, Go, Missing, SaveButton, Segments, Select, Stars, Title } from "./ui";

const plain = (s) => {
  const t = document.createElement("textarea");
  t.innerHTML = s || "";
  return t.value;
};
const when = (d) => {
  const t = new Date(String(d).replace(" +0000 UTC", "Z").replace(" ", "T"));
  const ok = isNaN(t) ? new Date(d) : t;
  return isNaN(ok) ? "" : ok.toLocaleDateString("en-US", { month: "long", year: "numeric" });
};

export default function Professor() {
  const { slug } = useParams();
  const all = useAll();
  const d = useProfessor(slug);
  if (!d) return <Missing what="professor" />;
  const s = d.summary;
  const x = { ...(all.by["p:" + slug] || { s: slug, co: d.identity.college, img: d.identity.imageUrl, x: 50, y: 30, t: [] }), n: d.identity.name, r: s.rating, c: s.numRatings };
  return <Page all={all} d={d} x={x} s={s} slug={slug} term={all.term} key={slug} />;
}

function Page({ all, d, x, s, slug, term }) {
  const rmp = d.sources?.rmp?.professorUrl;
  return (
    <main className="wrap page" data-college={tint(x.co)}>
      <Title>{x.n}</Title>
      <Header
        college={x.co}
        art={<Face p={x} big className="portrait" />}
        over={<Go to={`/professors?college=${encodeURIComponent(x.co)}&dep=${encodeURIComponent(d.identity.department)}`}>{d.identity.department}</Go>}
        title={x.n}
        r={s.rating}
        c={s.numRatings}
        scope={d.courses.length > 1 ? "across all classes" : ""}
        rank={x.top && `Top ${x.top}% in ${x.d}`}
      >
        {x.nx?.length > 0 ? <Coming label={`Teaching ${term}`} codes={x.nx} /> : d.lastTaught && <p className="coming"><span>Last taught {d.lastTaught}</span></p>}
        <div className="actions"><Go className="btn red" to={`/rate?professor=${slug}`}>Rate</Go><SaveButton p={x} text /><CompareButton s={slug} /></div>
      </Header>
      <Facts
        list={[
          s.hoursPerWeek != null && ["Hours a week", f1(s.hoursPerWeek), versus(all, "pro", "h", s.hoursPerWeek, ["Lighter than most", "Heavier than most"])],
          s.difficulty != null && ["Difficulty", f1(s.difficulty), `${versus(all, "pro", "f", s.difficulty, ["Easier than most", "Harder than most"])} (5 is hardest)`],
          s.wouldTakeAgainPct != null && ["Would take again", pct(s.wouldTakeAgainPct), "Of RateMyProfessors reviewers"],
          s.numComments > 0 && ["Comments", nf(s.numComments), "From students"],
        ]}
      />
      {(x.t?.length > 0 || d.awards.length > 0) && (
        <div className="known">
          {x.t?.map((t) => <span key={t} className="tag">{TAGS[t] || t.replace(/_/g, " ")}</span>)}
          {groupAwards(d.awards).map((a) => (
            <a key={a.award} className="tag" href={/^https?:/.test(a.sourceUrl) ? a.sourceUrl : undefined} target="_blank" rel="noreferrer"><Trophy weight="fill" />{a.award.replace(/ Award$/, "")} {a.years.join(", ")}</a>
          ))}
        </div>
      )}
      <Comments d={d} slug={slug} />
      <div className="split">
        <Classes list={d.courses} term={term} />
        <Picker list={d.courses} term={term} />
      </div>
      <div className="pair">
        {s.numRatings > 0 && <section className="slab"><h2>How they’re rated</h2><p className="sub">{plural(s.numRatings, "rating")} from every source</p><Bars g={x.g} /></section>}
        <Grades g={d.sources?.rmp?.gradeDistribution} />
      </div>
      <p className="fine">
        {/^https?:/.test(rmp) && <a className="link" href={rmp} target="_blank" rel="noreferrer">See them on RateMyProfessors</a>}
        <button type="button" className="link" onClick={() => openFeedback({ type: "professor", title: "Correct or remove this page", text: `Page: /professor/${slug}\n\n` })}>Are you {x.n}? Correct or remove this page</button>
      </p>
    </main>
  );
}

// One line per award, with every year they won it.
const groupAwards = (list) => {
  const out = [];
  for (const a of list) {
    const g = out.find((x) => x.award === a.award);
    g ? g.years.push(a.yearLabel) : out.push({ ...a, years: [a.yearLabel] });
  }
  return out;
};

function Classes({ list, term }) {
  const [every, setEvery] = useState(false);
  if (!list.length) return null;
  return (
    <section className="taught">
      <h2>Classes taught</h2>
      <ul>
        {list.slice(0, every ? undefined : 4).map((c) => {
          const inner = (
            <>
              {c.rating == null ? <span className="score-box" data-level="few" aria-label="No ratings">–</span> : <Score r={c.rating} c={c.numRatings} />}
              <span className="who">
                <b>{c.name}</b>
                <small>{code(c.code)}{c.numRatings > 0 && ` · ${plural(c.numRatings, "rating")}`}</small>
                <span className="terms">
                  {c.terms.slice(0, 3).map((t) => <i key={t} data-next={t === term}>{t}</i>)}
                  {c.terms.length > 3 && <small title={c.terms.slice(3).join(", ")}>+{c.terms.length - 3} earlier</small>}
                </span>
              </span>
            </>
          );
          return <li key={c.code}>{c.hasPage ? <Go to={`/class/${c.code}`}>{inner}</Go> : <span>{inner}</span>}</li>;
        })}
      </ul>
      {list.length > 4 && <button type="button" className="btn" onClick={() => setEvery(!every)}>{every ? "Show fewer" : `Show all ${list.length} classes`}</button>}
    </section>
  );
}

const GRADES = ["A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F", "W", "WF", "P", "NP", "I"];
// Grades reviewers say they got. A+ counts as A, as Northeastern doesn't give A+.
function Grades({ g }) {
  const n = {};
  for (const [k, v] of Object.entries(g || {})) {
    const key = k === "A+" ? "A" : k;
    if (GRADES.includes(key) && v > 0) n[key] = (n[key] || 0) + v;
  }
  const seen = GRADES.filter((k) => n[k]);
  if (!seen.length) return null;
  const letters = GRADES.slice(GRADES.indexOf(seen[0]), GRADES.indexOf(seen.at(-1)) + 1).filter((k) => n[k] || GRADES.indexOf(k) < 12);
  const top = Math.max(...Object.values(n));
  const total = Object.values(n).reduce((a, b) => a + b, 0);
  return (
    <section className="grades">
      <h2>Grades students got</h2>
      <p className="sub">Reported in {plural(total, "RateMyProfessors review")}</p>
      <ul>
        {letters.map((k, i) => (
          <li key={k} aria-label={`${k}: ${n[k] || 0}`}>
            <small>{n[k] || 0}</small>
            <motion.i initial={{ height: 0 }} whileInView={{ height: `${((n[k] || 0) / top) * 130 + 3}px` }} viewport={{ once: true }} transition={{ duration: 0.7, delay: i * 0.05, ease: [0.2, 0.8, 0.2, 1] }} />
            <b>{k}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

// Slides the old value out and the new one in when the class changes.
const Swap = ({ children }) => (
  <b>
    <AnimatePresence mode="popLayout" initial={false}>
      <motion.span key={children} initial={{ y: 18, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -18, opacity: 0 }} transition={{ duration: 0.25 }}>
        {children}
      </motion.span>
    </AnimatePresence>
  </b>
);

// Pick the class you'd take with them and see how that one went.
function Picker({ list, term }) {
  const rows = useMemo(() => list.toSorted((a, b) => b.numRatings - a.numRatings), [list]);
  const [k, setK] = useState((rows.find((r) => r.lastTerm === term && r.numRatings) || rows[0])?.code);
  const c = rows.find((r) => r.code === k);
  if (!c) return null;
  return (
    <aside className="panel">
      <h2>Which class are you taking?</h2>
      <Select wide label="Class" value={k} set={setK} options={rows.map((r) => [r.code, `${code(r.code)} · ${r.name}`])} />
      <div className="boxed">
        <div><small>Rating</small><Swap>{f1(c.rating)}</Swap></div>
        <div><small>Hours a week</small><Swap>{f1(c.hoursPerWeek)}</Swap></div>
        <div><small>Difficulty</small><Swap>{f1(c.difficulty)}</Swap></div>
        <div><small>{c.lastTerm === term ? "Teaching" : "Last taught"}</small><Swap>{c.lastTerm || "–"}</Swap></div>
      </div>
      {c.hasPage && <Go className="btn red" to={`/class/${c.code}`}>See who else teaches it</Go>}
      <p>Based on {plural(c.numRatings, "rating")} for this class</p>
    </aside>
  );
}

const SEASON = { Spring: 1, Summer: 2, Fall: 3, Winter: 4 };
const termTime = (t = "") => +t.slice(-4) * 10 + (SEASON[t.split(" ")[0]] || 0);
const time = (r) => r.ours ? termTime(r.when) : +new Date(r.date ? String(r.date).replace(" +0000 UTC", "Z").replace(" ", "T") : r.created_utc) || 0;
const ORDER = [
  ["new", "Newest first", (a, b) => time(b) - time(a)],
  ["old", "Oldest first", (a, b) => time(a) - time(b)],
  ["high", "Highest rated", (a, b) => b.quality - a.quality],
  ["low", "Lowest rated", (a, b) => a.quality - b.quality],
];
const MOODS = [["all", "Any opinion"], ["positive", "Positive"], ["neutral", "Neutral"], ["negative", "Negative"]];

function Comments({ d, slug }) {
  const reviews = useMemo(() => (d.sources?.rmp?.reviews || []).filter((r) => r.comment?.trim()), [d]);
  const reddit = useMemo(() => (d.redditMentions || []).filter((r, i, a) => a.findIndex((x) => x.body === r.body) === i), [d]);
  // RateMyHusky comments come only to signed-in students; signed out, there's just a count.
  const user = useUser();
  const survey = d.sources?.survey || {};
  const [mine, setMine] = useState(survey.reviews || []);
  useEffect(() => {
    if (!user) return setMine([]);
    api(`/api/professors/${encodeURIComponent(slug)}/full`).then((r) => setMine(r.data?.sources?.survey?.reviews || []));
  }, [user, slug]);
  const ours = useMemo(() => mine.map((r) => ({ id: r.id, ours: true, quality: r.rating, courseCode: r.course, when: r.when, comment: r.comment })), [mine]);
  const locked = user ? 0 : survey.lockedReviews || 0;
  const count = { husky: ours.length || survey.lockedReviews || 0, rmp: reviews.length, reddit: reddit.length };
  const [chosen, setFrom] = useState(null);
  const from = chosen && count[chosen] ? chosen : (locked ? ["rmp", "reddit", "husky"] : ["husky", "rmp", "reddit"]).find((k) => count[k]);
  const [cls, setCls] = useState("all");
  const [order, setOrder] = useState("new");
  const [mood, setMood] = useState("all");
  const [q, setQ] = useState("");
  const [n, setN] = useState(6);
  const of = (r) => r.courseCode || r.course;
  const starred = from === "husky" ? ours : reviews;
  const codes = [...new Set(starred.map(of).filter(Boolean))].sort();
  if (!from)
    return (
      <section className="comments">
        <h2>No written comments yet</h2>
        <p className="sub">Took a class with them? Yours would be the first.</p>
        <Go className="btn" to={`/rate?professor=${slug}`}>Rate this professor</Go>
      </section>
    );
  const rmp = from !== "reddit";
  const text = q.trim().toLowerCase();
  const list = (rmp ? starred : reddit)
    .filter((r) => (rmp ? cls === "all" || of(r) === cls : mood === "all" || (r.sentiment || "neutral") === mood))
    .filter((r) => !text || (r.comment || r.body).toLowerCase().includes(text))
    .toSorted(ORDER.find((o) => o[0] === order)[2]);
  const move = (v) => (setFrom(v), setN(6), setOrder("new"), setCls("all"));
  return (
    <section className="comments">
      <div className="head">
        <h2>What students say</h2>
        {Object.values(count).filter(Boolean).length > 1 && <Segments label="Source" value={from} set={move} options={[["husky", "RateMyHusky"], ["rmp", "RateMyProfessors"], ["reddit", "Reddit"]].filter(([k]) => count[k]).map(([k, name]) => [k, `${name} ${nf(count[k])}`])} />}
      </div>
      {from === "husky" && locked > 0 ? (
        <div className="empty locked">
          <p>{plural(locked, "comment")} from students on RateMyHusky.</p>
          <button type="button" className="btn red" onClick={() => askSignIn("Sign in to read them")}>Sign in to read</button>
        </div>
      ) : (<>
      <div className="tools">
        <label className="search-in"><input type="search" aria-label="Search comments" placeholder="Search comments" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        {rmp && codes.length > 1 && <Select label="Class" value={cls} set={setCls} options={[["all", "All classes"], ...codes.map((c) => [c, code(c)])]} />}
        {!rmp && <Select label="Opinion" value={mood} set={setMood} options={MOODS} />}
        <Select label="Sort comments" value={order} set={setOrder} options={rmp ? ORDER : ORDER.slice(0, 2)} />
      </div>
      {list.length ? (
        <ul>
          {list.slice(0, n).map((r) => <Comment key={r.id || r.permalink} r={r} />)}
        </ul>
      ) : (
        <div className="empty">
          <p>No comments match that.</p>
          <button type="button" className="link" onClick={() => (setQ(""), setCls("all"), setMood("all"))}>Show all comments</button>
        </div>
      )}
      {list.length > n && <button type="button" className="btn" onClick={() => setN(n + 12)}>Show more comments</button>}
      </>)}
    </section>
  );
}
function Comment({ r }) {
  const [open, setOpen] = useState(false);
  const text = plain(r.comment || r.body);
  const long = text.length > 280;
  return (
    <li>
      {r.permalink ? (
        <p className="from"><a href={`https://www.reddit.com${r.permalink}`} target="_blank" rel="noreferrer">r/{r.subreddit}</a><small>{when(r.created_utc)}</small>{r.sentiment && r.sentiment !== "neutral" && <span className="mood" data-mood={r.sentiment}>{r.sentiment === "positive" ? "Positive" : "Negative"}</span>}</p>
      ) : (
        <p className="from">
          <Stars n={r.quality} />
          <small>{[code(r.courseCode || r.course || ""), r.ours ? r.when : when(r.date), /^[A-F][+-]?$/.test(r.grade) && `Grade ${r.grade}`].filter(Boolean).join(" · ")}</small>
          {r.ours && <button type="button" className="report" onClick={() => openFeedback({ type: "reviewreport", title: "Report this comment", text: `Review ${r.id}\n\n` })}>Report</button>}
        </p>
      )}
      <p className={long && !open ? "clip" : undefined}>{text}</p>
      {long && <button type="button" className="link" onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</button>}
    </li>
  );
}
