import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { CheckCircle, Plus } from "@phosphor-icons/react";
import { api, askSignIn, useUser } from "./account";
import { code, f1, useAll } from "./data";
import { Face, Finder, Go, Title, useGo } from "./ui";

const OVERALL = [[5, "Amazing"], [4, "Good"], [3, "Okay"], [2, "Poor"], [1, "Awful"]];
const DIFFICULTY = [[1, "Very easy"], [2, "Easy"], [3, "Moderate"], [4, "Hard"], [5, "Very hard"]];
const HOURS = [["0-2", "0–2 hours"], ["3-4", "3–4 hours"], ["5-7", "5–7 hours"], ["8-10", "8–10 hours"], ["10+", "10+ hours"]];
const GRADES = ["A", "A-", "B+", "B", "B-", "C+", "C", "C- or below"];
const SEASONS = [["Fall", "Fall"], ["Spring", "Spring"], ["Summer 1", "Summer 1"], ["Summer 2", "Summer 2"], ["Summer", "Full summer"]];
const STEPS = ["who", "course", "term", "rating", "difficulty", "hours", "grade", "comment"];
const RULES = { email: "an email address", link: "a link", promo: "a promo code", phone: "a phone number" };
const newCode = (t) => t.replace(/\s+/g, "").toUpperCase();

function Choices({ options, value, pick, wide }) {
  return (
    <div className={wide ? "choices wide" : "choices"}>
      {options.map(([v, label, note], i) => (
        <motion.button key={v} type="button" aria-pressed={v === value} onClick={() => pick(v)} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }} whileTap={{ scale: 0.96 }}>
          <b>{label}</b>
          {note && <small>{note}</small>}
        </motion.button>
      ))}
    </div>
  );
}

export default function Rate() {
  const [params] = useSearchParams();
  const slug = params.get("professor");
  return <Flow key={slug || ""} slug={slug} />;
}

function Flow({ slug }) {
  const all = useAll();
  const user = useUser();
  const go = useGo();
  const known = slug && all.by["p:" + slug];
  const [a, setA] = useState(() => ({ professor: known ? { slug, name: known.n, department: known.d } : undefined, comment: "" }));
  const [step, setStep] = useState(known ? "course" : "who");
  const [start, setStart] = useState(null);
  const [taught, setTaught] = useState(null);
  const [rated, setRated] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [site, setSite] = useState(""); // a field people never see; bots fill it
  const heading = useRef(null);
  const who = a.professor?.slug;

  useEffect(() => {
    if (user) api("/api/rate/start").then((r) => r.ok && setStart(r.data));
  }, [user]);
  useEffect(() => {
    setTaught(null);
    setRated([]);
    if (!who || !user) return;
    api(`/api/professors/${encodeURIComponent(who)}/full`).then((r) => setTaught(r.data?.courses || []));
    api(`/api/rate/professors/${encodeURIComponent(who)}`).then((r) => r.ok && setRated(r.data.ratedCourses));
  }, [who, user]);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    scrollTo(0, 0);
  }, [step]);

  const to = (next) => (setError(""), setStep(next));
  const answer = (more, next) => (setA((old) => ({ ...old, ...more })), to(next));
  const i = STEPS.indexOf(step);
  const back = () => to(STEPS[i - 1]);

  // Choosing a course you've rated opens your old answers, to update them.
  const chooseCourse = (c) => {
    const old = rated.find((r) => r.code === c.code);
    answer({ course: c, ...(old ? { updating: true, term: old.term, rating: old.rating, difficulty: old.difficulty, hours: old.hours, grade: old.grade, comment: old.comment } : { updating: false }) }, "term");
  };

  const submit = async () => {
    setBusy(true);
    setError("");
    const p = a.professor;
    const r = await api("/api/rate", {
      method: "POST",
      body: {
        professor: p.slug ? { slug: p.slug } : { name: p.name, department: p.department || null },
        course: { code: a.course.code, name: a.course.isNew ? a.course.name : null },
        term: a.term, rating: a.rating, difficulty: a.difficulty, hours: a.hours, grade: a.grade || null,
        comment: a.comment, website: site,
        opened: start?.opened, deviceToken: start?.deviceToken,
      },
    });
    setBusy(false);
    if (r.ok) return to("thanks");
    if (r.data?.error === "comment_blocked")
      return setError(r.data.rule ? `Take out ${RULES[r.data.rule] || "that text"} and send again.` : "That comment breaks the rules. Edit it and send again.");
    setError(r.status === 401 ? "Sign in again to send this." : r.data?.error || "Couldn’t send your rating. Try again.");
  };

  if (!user)
    return (
      <main className="wrap rate-page start">
        <Title>Rate a professor</Title>
        {known && <Face p={known} big />}
        <h1>{known ? `How was ${known.n}?` : "Rate a class you took"}</h1>
        <p className="sub">Eight quick questions, about a minute. Your name is never shown.</p>
        <button type="button" className="btn red" onClick={() => askSignIn("Sign in to rate")}>Sign in to start</button>
      </main>
    );

  if (step === "thanks")
    return (
      <main className="wrap rate-page thanks">
        <Title>Thank you</Title>
        <motion.span initial={{ scale: 0, rotate: -40 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 260, damping: 14 }}><CheckCircle weight="fill" /></motion.span>
        <h1>{a.updating ? "Rating updated" : "Rating sent"}</h1>
        <p className="sub">{a.comment ? "Comments show once they pass a check or our team reads them." : "It counts on their page once it’s accepted."}</p>
        <div className="actions">
          {who && <Go className="btn red" to={`/professor/${who}`}>See {a.professor.name}’s page</Go>}
          <button type="button" className="btn" onClick={() => (setA({ comment: "" }), to("who"))}>Rate another</button>
        </div>
      </main>
    );

  const courses = (taught || []).map((c) => ({ code: c.code, name: c.name, terms: c.terms }));
  const terms = a.course?.terms?.filter((t) => t !== all.term).slice(0, 8) || [];
  const year = new Date().getFullYear();

  return (
    <main className="wrap rate-page">
      <Title>Rate a professor</Title>
      {a.professor && step !== "who" && (
        <div className="rating-whom">
          <Face p={known && who === slug ? known : all.by["p:" + who] || { n: a.professor.name }} />
          <span>
            <b>{a.professor.name}</b>
            <small>{a.course && i > 1 ? `${code(a.course.code)}${a.term && i > 2 ? ` · ${a.term}` : ""}` : a.professor.department}</small>
          </span>
        </div>
      )}
      <AnimatePresence mode="wait" initial={false}>
        <motion.section key={step} data-step={step} initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -40 }} transition={{ duration: 0.22 }}>
          <h1 ref={heading} tabIndex={-1}>
            {{ who: "Who are you rating?", course: "Which class?", term: "When did you take it?", rating: "How was it overall?", difficulty: "How hard was it?", hours: "Hours a week outside class?", grade: "What grade did you get?", comment: "Anything others should know?" }[step]}
          </h1>

          {step === "who" && <Who pick={(professor) => answer({ professor, course: undefined, term: undefined, updating: false }, "course")} />}

          {step === "course" && (
            <>
              {who && !taught && <p className="sub" role="status">Loading their classes…</p>}
              {courses.length > 0 && <Choices wide value={a.course?.code} options={courses.slice(0, 9).map((c) => [c.code, code(c.code), rated.some((r) => r.code === c.code) ? `${c.name} · update your rating` : c.name])} pick={(k) => chooseCourse(courses.find((c) => c.code === k))} />}
              <OtherCourse own={courses} pick={chooseCourse} />
            </>
          )}

          {step === "term" && (
            <>
              {terms.length > 0 && <Choices value={a.term} options={terms.map((t) => [t, t])} pick={(term) => answer({ term }, "rating")} />}
              <OtherTerm year={year} open={!terms.length} pick={(term) => answer({ term }, "rating")} />
            </>
          )}

          {step === "rating" && <Choices value={a.rating} options={OVERALL.map(([v, l]) => [v, l, `${v} of 5`])} pick={(rating) => answer({ rating }, "difficulty")} />}
          {step === "difficulty" && <Choices value={a.difficulty} options={DIFFICULTY.map(([v, l]) => [v, l, `${v} of 5`])} pick={(difficulty) => answer({ difficulty }, "hours")} />}
          {step === "hours" && <Choices value={a.hours} options={HOURS} pick={(hours) => answer({ hours }, "grade")} />}
          {step === "grade" && (
            <>
              <Choices value={a.grade} options={GRADES.map((g) => [g, g])} pick={(grade) => answer({ grade }, "comment")} />
              <button type="button" className="link" onClick={() => answer({ grade: null }, "comment")}>Rather not say</button>
            </>
          )}

          {step === "comment" && (
            <form className="form" onSubmit={(e) => (e.preventDefault(), submit())}>
              <label>
                <span>Optional. Tips, how exams felt, what to expect.</span>
                <textarea rows={6} maxLength={2000} value={a.comment} onChange={(e) => setA({ ...a, comment: e.target.value })} />
              </label>
              {a.comment.length > 1800 && <small>{2000 - a.comment.length} characters left</small>}
              <input className="hp" name="website" tabIndex={-1} autoComplete="off" aria-hidden="true" value={site} onChange={(e) => setSite(e.target.value)} />
              <p className="sub">{code(a.course.code)} · {a.term} · {OVERALL.find((o) => o[0] === a.rating)?.[1]} ({f1(a.rating)}) · {a.hours} hrs a week</p>
              {error && <p className="err" role="alert">{error}</p>}
              <button className="btn red" disabled={busy || !start}>{busy ? "Sending…" : a.updating ? "Update rating" : "Submit rating"}</button>
            </form>
          )}
        </motion.section>
      </AnimatePresence>

      <footer className="progress">
        <div role="progressbar" aria-label="Question" aria-valuemin={1} aria-valuemax={STEPS.length} aria-valuenow={i + 1}>
          {STEPS.map((s, n) => <i key={s}><motion.b initial={false} animate={{ width: n <= i ? "100%" : "0%" }} /></i>)}
        </div>
        <button type="button" className="link" onClick={i ? back : () => go("/")}>{i ? "Back" : "Leave"}</button>
        <small>{i + 1} of {STEPS.length}</small>
      </footer>
    </main>
  );
}

function Who({ pick }) {
  const all = useAll();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [department, setDepartment] = useState("");
  return (
    <>
      <Finder label="Search for a professor" placeholder="Professor name" only="pros" onPick={(x) => pick({ slug: x.s, name: x.n, department: x.d })} />
      {!adding ? (
        <button type="button" className="link" onClick={() => setAdding(true)}>Can’t find them? Add a professor</button>
      ) : (
        <form className="form" onSubmit={(e) => (e.preventDefault(), pick({ slug: null, name: name.trim(), department: department.trim() || null }))}>
          <label><span>First and last name</span><input autoFocus required pattern=".*\S\s+\S.*" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label>
            <span>Department (optional)</span>
            <input list="departments" maxLength={80} value={department} onChange={(e) => setDepartment(e.target.value)} />
          </label>
          <datalist id="departments">{[...new Set(all.pros.map((p) => p.d))].filter(Boolean).sort().map((d) => <option key={d} value={d} />)}</datalist>
          <p className="sub">New professors show up after a quick check by our team.</p>
          <button className="btn red">Continue</button>
        </form>
      )}
    </>
  );
}

function OtherCourse({ own, pick }) {
  const all = useAll();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [name, setName] = useState("");
  const k = newCode(typed);
  const hit = all.by["c:" + k];
  const full = /^[A-Z]{2,5}\d{4}[A-Z]?$/.test(k);
  if (!open) return <button type="button" className="link" onClick={() => setOpen(true)}><Plus /> A different class</button>;
  return (
    <form
      className="form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!full) return;
        const mine = own.find((c) => c.code === k);
        pick(mine || { code: k, name: hit?.n || name.trim(), terms: [], isNew: !hit });
      }}
    >
      <label><span>Class code, like CS 3500</span><input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} /></label>
      {hit && <p className="sub">{hit.n}</p>}
      {full && !hit && <label><span>We don’t have this code. What’s the class called?</span><input required minLength={3} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>}
      <button className="btn" disabled={!full}>Use this class</button>
    </form>
  );
}

function OtherTerm({ year, open: first, pick }) {
  const [open, setOpen] = useState(first);
  const [season, setSeason] = useState("Fall");
  if (!open) return <button type="button" className="link" onClick={() => setOpen(true)}>A different term</button>;
  return (
    <div className="other-term">
      <Choices value={season} options={SEASONS} pick={setSeason} />
      <Choices value={null} options={[0, 1, 2, 3, 4].map((n) => [year - n, String(year - n)])} pick={(y) => pick(`${season} ${y}`)} />
    </div>
  );
}
