import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { ArrowUp, PawPrint, X } from "@phosphor-icons/react";
import { api, askSignIn, useUser } from "./account";
import { code, f1, plural } from "./data";
import { Go } from "./ui";

// Site-help links use the live site's addresses.
const here = (href) => href.replace(/^\/professors\/(?=.)/, "/professor/").replace(/^\/courses\/(?=.)/, "/class/").replace(/^\/bookmarks/, "/saved");
const pageOf = (path) => {
  const [, kind, arg] = path.split("/");
  if (kind === "professor") return { professor: decodeURIComponent(arg) };
  if (kind === "class") return { course: decodeURIComponent(arg) };
  return null;
};
const STARTERS = ["How do saved professors work?", "Who teaches CS 3000?", "Is PHYS 1145 a lot of work?"];

export default function Paws() {
  const { pathname } = useLocation();
  const user = useUser();
  const [open, setOpen] = useState(false);
  const [chat, setChat] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [ideas, setIdeas] = useState([]);
  const end = useRef(null);
  const page = pageOf(pathname);
  const about = page && Object.entries(page)[0].join("=");

  useEffect(() => {
    setIdeas([]);
    if (open && page) api(`/api/ask/suggestions?${about}`).then((r) => setIdeas(r.data?.questions?.slice(0, 3) || []));
  }, [open, about]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [chat, busy]);
  useEffect(() => {
    if (!open) return;
    const esc = (e) => e.key === "Escape" && setOpen(false);
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [open]);

  const send = async (shown, body) => {
    if (busy) return;
    setText("");
    setBusy(true);
    setChat((c) => [...c, { q: shown }]);
    const previous = chat.findLast((m) => m.r?.asked_as)?.r.asked_as;
    const r = await api("/api/chat", { method: "POST", body: { ...(page && { page }), ...(previous && { previous }), ...body } });
    const reply = r.data?.mode || r.data?.message ? r.data : { mode: "error", message: "Couldn’t reach Professor Paws. Try again." };
    setChat((c) => c.map((m, i) => (i === c.length - 1 ? { ...m, r: reply, signIn: r.status === 401 } : m)));
    setBusy(false);
  };
  const ask = (q) => q.trim().length > 1 && send(q.trim(), { q: q.trim() });

  return (
    <>
      <motion.button type="button" className="paws-open" aria-expanded={open} aria-label={open ? "Close Professor Paws" : "Ask Professor Paws"} onClick={() => setOpen(!open)} whileTap={{ scale: 0.92 }} whileHover={{ y: -3 }}>
        {open ? <X weight="bold" /> : <PawPrint weight="fill" />}
        {!open && <span>Ask Paws</span>}
      </motion.button>
      <AnimatePresence>
        {open && (
          <motion.aside className="paws" aria-label="Professor Paws" initial={{ opacity: 0, y: 30, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 20, scale: 0.97 }} transition={{ type: "spring", stiffness: 340, damping: 30 }}>
            <header>
              <span><PawPrint weight="fill" /></span>
              <div>
                <b>Professor Paws</b>
                <small>Answers from student reviews</small>
              </div>
            </header>
            <div className="talk" aria-live="polite">
              {!chat.length && <p className="hello"><b>What do you want to know?</b> Ask about a professor, a class, or how the site works.</p>}
              {chat.map((m, i) => (
                <div key={i} className="turn">
                  <p className="mine-q">{m.q}</p>
                  {m.r && <Reply r={m.r} q={m.q} send={send} />}
                  {m.signIn && <button type="button" className="btn red" onClick={() => askSignIn("Sign in to ask")}>{user ? "Ask again" : "Sign in"}</button>}
                </div>
              ))}
              {busy && <p className="typing" role="status" aria-label="Thinking"><i /><i /><i /></p>}
              <div ref={end} />
            </div>
            {!chat.length && (
              <div className="ideas">
                {(ideas.length ? ideas : STARTERS).map((q) => <button key={q} type="button" className="chip" onClick={() => ask(q)}>{q}</button>)}
              </div>
            )}
            <form onSubmit={(e) => (e.preventDefault(), ask(text))}>
              <input autoFocus aria-label="Your question" placeholder="Ask a question" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
              <button className="go" aria-label="Send" disabled={busy || text.trim().length < 2}><ArrowUp weight="bold" /></button>
            </form>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
}

const Prof = ({ slug, name, children }) => (
  <li>{slug ? <Go to={`/professor/${slug}`}><b>{name}</b></Go> : <b>{name}</b>} <small>{children}</small></li>
);

function Reply({ r, q, send }) {
  const help = (o) => (
    <button key={o.id} type="button" className="chip" onClick={() => send(o.title, { help_id: o.id, q: o.title })}>{o.title}</button>
  );
  return (
    <div className="answer">
      {r.warning && <p className="err">{r.warning}</p>}
      {(r.message || r.banner) && <p>{r.message || r.banner}</p>}
      {r.cards ? (
        <>
          <p>{r.cards.summary}</p>
          {r.cards.entities.map((c) => (
            <article key={c.name}>
              <b>{c.name}</b>
              {c.rating != null && <small>{f1(c.rating)} rating{c.total_reviews ? ` from ${plural(c.total_reviews, "review")}` : ""}</small>}
              {(c.points?.length ? c.points : c.says).map((p, i) => <p key={i}>{p.label && <b>{p.label}: </b>}{p.text}</p>)}
            </article>
          ))}
        </>
      ) : (
        r.answer && <p>{r.answer}</p>
      )}
      {r.links?.map((l) => <Go key={l.href} className="link" to={here(l.href)}>{l.label}</Go>)}
      {r.menu && <div className="ideas">{r.menu.map(help)}</div>}
      {r.options && (
        <div className="ideas">
          {r.options.map(help)}
          <button type="button" className="chip" onClick={() => send("No, something else", { q, skip_help: true })}>No, something else</button>
        </div>
      )}
      {r.matches && (
        <div className="ideas">
          {r.matches.map((m) => (
            <button key={m.slug || m.name} type="button" className="chip" onClick={() => send(m.name, m.slug ? { q, professor_slugs: [m.slug] } : { q: m.pick || m.name })}>{m.name} · {m.detail || m.department}</button>
          ))}
        </div>
      )}
      {r.teachers && <ul>{r.teachers.map((t) => <Prof key={t.name} slug={t.slug} name={t.name}>{f1(t.rating)}{t.teaching_next && ` · teaching ${r.upcoming_term}`}</Prof>)}</ul>}
      {r.mode === "course_list" && <ul>{r.courses.map((c) => <Prof key={c.code} name={<Go to={`/class/${c.code}`}>{code(c.code)}</Go>}>{c.name}</Prof>)}</ul>}
      {r.sources?.length > 0 && (
        <details>
          <summary>{plural(r.sources.length, "source")}</summary>
          <ul>{r.sources.map((s) => <li key={s.source_id}>[{s.source_id}] {s.snippet}</li>)}</ul>
        </details>
      )}
      {r.comments?.length > 0 && (
        <ul>
          {r.comments.slice(0, 3).map((c, i) => (
            <li key={i} className="quote">
              <span>{c.snippet}</span>
              {c.permalink && <a href={`https://www.reddit.com${c.permalink}`} target="_blank" rel="noreferrer">Read on Reddit</a>}
            </li>
          ))}
        </ul>
      )}
      {r.disclaimer && <small>{r.disclaimer}</small>}
    </div>
  );
}
