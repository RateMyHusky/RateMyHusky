import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { useNavigate } from "react-router-dom";
import { CaretDown, CaretLeft, CaretRight, Check, Heart, MagnifyingGlass, Moon, Plus, Star, Sun, X } from "@phosphor-icons/react";
import { AnimatePresence, animate, motion, useInView, useReducedMotion } from "motion/react";
import { DropdownMenu as M, Select as S } from "radix-ui";
import { Score, Teaches, count, dept } from "./look";
import { toggleSaved, useSaved, useSavedClasses } from "./account";
import { COLLEGES, code, f1, find, nf, plural, useAll, warm } from "./data";

const initials = (n) =>
  n.split(" ").filter(Boolean).map((w) => w[0]).filter((_, i, a) => !i || i === a.length - 1).join("");

export function Face({ p, big, className = "" }) {
  const [bad, setBad] = useState(false);
  return (
    <span className={`face ${className}`} data-college={p.img && !bad ? undefined : COLLEGES[p.co]}>
      {p.img && !bad ? (
        <img src={p.img} alt="" loading={big ? "eager" : "lazy"} onError={() => setBad(true)} style={{ objectPosition: `${p.x}% ${p.y}%` }} />
      ) : (
        <b aria-hidden="true">{initials(p.n)}</b>
      )}
    </span>
  );
}

// Moves to a page once its data is here. The portrait you clicked grows into the next page.
let landed;
export const arrive = () => landed?.();
export function useGo() {
  const navigate = useNavigate();
  return async (to, el) => {
    await warm(to).catch(() => {});
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return navigate(to);
    const face = el?.querySelector(".face");
    if (face && to.startsWith("/professor/")) {
      document.querySelectorAll(".face").forEach((f) => (f.style.viewTransitionName = ""));
      face.style.viewTransitionName = "portrait";
    }
    document.startViewTransition(
      () =>
        new Promise((done) => {
          landed = done;
          setTimeout(done, 700);
          navigate(to);
        }),
    );
  };
}
export function Go({ to, children, ...rest }) {
  const go = useGo();
  return (
    <a
      href={to}
      onPointerEnter={() => warm(to).catch(() => {})}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
        e.preventDefault();
        go(to, e.currentTarget);
      }}
      {...rest}
    >
      {children}
    </a>
  );
}

// Up to three professors to compare, kept in this browser.
function shelf(key, max = Infinity) {
  let list = [];
  try {
    list = JSON.parse(localStorage[key] || "[]").slice(0, max);
  } catch {}
  const subs = new Set();
  const flip = (s) => {
    list = list.includes(s) ? list.filter((x) => x !== s) : [...list, s].slice(0, max);
    try {
      localStorage[key] = JSON.stringify(list);
    } catch {}
    subs.forEach((f) => f());
  };
  return [() => useSyncExternalStore((f) => (subs.add(f), () => subs.delete(f)), () => list), flip];
}
export const MAX = 3;
export const [usePicked, pick] = shelf("rmhCompare", MAX);
// The class people were choosing for when they started comparing, if any.
export const comparingFor = {
  get: () => localStorage.getItem("rmhCompareFor") || "",
  set: (k) => (k ? localStorage.setItem("rmhCompareFor", k) : localStorage.removeItem("rmhCompareFor")),
};

export function SaveButton({ p, text, className = "" }) {
  const type = p.course ? "course" : "professor";
  const pros = useSaved(),
    classes = useSavedClasses();
  const on = (p.course ? classes : pros).includes(p.s);
  return (
    <button type="button" className={text ? "btn plain" : `heart ${className}`} aria-pressed={on} aria-label={text ? undefined : `Save ${p.n}`} onClick={() => toggleSaved(type, p.s)}>
      <motion.span key={on} initial={on ? { scale: 0.6 } : false} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 500, damping: 14 }}>
        <Heart weight={on || !(text || className) ? "fill" : "regular"} />
      </motion.span>
      {text && (on ? "Saved" : "Save")}
    </button>
  );
}
export function CompareButton({ s, cls, className = "btn plain" }) {
  const list = usePicked();
  const on = list.includes(s);
  const full = !on && list.length >= MAX;
  return (
    <button type="button" className={className} aria-pressed={on} disabled={full} title={full ? `You can compare ${MAX} at a time` : undefined} onClick={() => (!on && comparingFor.set(cls), pick(s))}>
      {on ? <Check weight="bold" /> : <Plus />} {on ? "Comparing" : "Compare"}
    </button>
  );
}

export const Rate = ({ r, c }) => (
  <span className="rate">
    <Star weight="fill" />
    <b>{f1(r)}</b>
    {c != null && <small>({nf(c)})</small>}
  </span>
);
export const Stars = ({ n }) => (
  <span className="stars" role="img" aria-label={`${f1(n)} out of 5`}>
    {[0, 1].map((on) => (
      <span key={on} style={on ? { clipPath: `inset(0 ${100 - (n / 5) * 100}% 0 0)` } : undefined}>
        {[1, 2, 3, 4, 5].map((i) => <Star key={i} weight="fill" />)}
      </span>
    ))}
  </span>
);

// Rises into place the first time it scrolls into view. `i` staggers a row.
export const Rise = ({ i = 0, className, children, as = "div" }) => {
  const Tag = motion[as];
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y: 28 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "0px 0px -40px" }}
      transition={{ type: "spring", stiffness: 210, damping: 26, delay: (i % 5) * 0.055 }}
    >
      {children}
    </Tag>
  );
};

// Counts up to a number when it first appears.
export function Count({ n, show = f1 }) {
  const el = useRef(null);
  const seen = useInView(el, { once: true });
  const still = useReducedMotion();
  useEffect(() => {
    if (n == null || !seen || still) return;
    const run = animate(n * 0.4, n, { duration: 0.9, ease: [0.2, 0.8, 0.2, 1], onUpdate: (v) => el.current && (el.current.textContent = show(v)), onComplete: () => el.current && (el.current.textContent = show(n)) });
    return () => run.stop();
  }, [n, seen, still]);
  return <span ref={el}>{show(n)}</span>;
}

export function ThemeButton() {
  const [dark, setDark] = useState(document.documentElement.dataset.theme === "dark");
  const flip = (e) => {
    const root = document.documentElement;
    const next = dark ? "light" : "dark";
    const apply = () => {
      root.dataset.theme = next;
      try {
        localStorage.rmhTheme = next;
      } catch {}
      setDark(!dark);
    };
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return apply();
    const b = e.currentTarget.getBoundingClientRect();
    const x = b.left + b.width / 2,
      y = b.top + b.height / 2;
    root.style.setProperty("--x", `${x}px`);
    root.style.setProperty("--y", `${y}px`);
    root.style.setProperty("--r", `${Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))}px`);
    root.classList.add("theming");
    document.startViewTransition(apply).finished.finally(() => root.classList.remove("theming"));
  };
  return (
    <button type="button" className="theme" aria-label={dark ? "Use light theme" : "Use dark theme"} onClick={flip}>
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

// A professor. On a class page (`cls`), the score is for that class, and the card says so.
export function Card({ p, note, i, rank, cls, first }) {
  const { by } = useAll();
  const overall = cls && by["p:" + p.s];
  return (
    <Rise as="article" className="card" i={i}>
      <Go to={p.to}>
        <span className="photo"><Face p={p} /></span>
        <span className="line"><b>{rank && `${rank}. `}{p.n}</b><Score r={p.r} c={p.c} /></span>
        {cls ? (
          <>
            <small>{p.r == null ? `No ratings in ${code(cls)} yet` : `${count(p.c)} in ${code(cls)}${note || p.h != null ? ` · ${note || `${f1(p.h)} hrs/week`}` : ""}`}</small>
            {overall?.r != null && overall.c > p.c && <small>{f1(overall.r)} across all their classes</small>}
          </>
        ) : (
          <>
            <Teaches p={p} n={4} first={first} />
            <small>{[p.h != null && `${f1(p.h)} hrs/week`, p.c > 0 && p.c < 10 ? count(p.c) : dept(p.d)].filter(Boolean).join(" · ")}</small>
          </>
        )}
      </Go>
      <SaveButton p={p} />
      {cls && <CompareButton s={p.s} cls={cls} className="choose" />}
    </Rise>
  );
}

// Search with suggestions. Before you type, it offers popular classes.
const POPULAR = ["CS3000", "FINA3303", "PHYS1145", "PSYC1101", "GE1501"];
export function Finder({ label, only, big, placeholder, onPick }) {
  const all = useAll();
  const go = useGo();
  const id = useId();
  const input = useRef(null);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(0);
  const typed = text.trim();
  const hits = typed ? find(all, text, { only, n: 6 }) : only ? [] : POPULAR.map((k) => all.by["c:" + k]).filter(Boolean);
  const choose = (x) => {
    setText("");
    setOpen(false);
    input.current.blur();
    onPick(x);
  };
  const submit = () => {
    if (hits[at] && typed) return choose(hits[at]);
    if (!typed || only) return input.current.focus();
    input.current.blur();
    go(`/courses?q=${encodeURIComponent(typed)}`);
  };
  const keys = (e) => {
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && hits.length) {
      e.preventDefault();
      setAt((at + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % hits.length);
    } else if (e.key === "Enter") submit();
    else if (e.key === "Escape") input.current.blur();
  };
  const show = open && (typed || hits.length > 0);
  return (
    <div className="finder" data-big={big} data-open={open}>
      <label>
        {big && <b>Professor or class</b>}
        <input
          ref={input}
          role="combobox"
          aria-label={label}
          aria-expanded={!!show}
          aria-controls={id}
          aria-activedescendant={show && hits[at] ? `${id}-${at}` : undefined}
          autoComplete="off"
          spellCheck="false"
          placeholder={placeholder}
          value={text}
          onFocus={() => (setOpen(true), setAt(0))}
          onBlur={() => setOpen(false)}
          onChange={(e) => (setText(e.target.value), setAt(0))}
          onKeyDown={keys}
        />
      </label>
      <button type="button" className="go" aria-label="Search" onPointerDown={(e) => e.preventDefault()} onClick={submit}>
        <MagnifyingGlass weight="bold" />
        {big && <span>Search</span>}
      </button>
      <AnimatePresence>
        {show && (
          <motion.div className="hits" initial={{ opacity: 0, y: -8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.18 }}>
            {!typed && <p>Popular classes</p>}
            <ul id={id} role="listbox" aria-label="Suggestions">
              {hits.map((x, i) => (
                <li key={x.to} id={`${id}-${i}`} role="option" aria-selected={i === at} onPointerMove={() => setAt(i)} onPointerDown={(e) => (e.preventDefault(), choose(x))}>
                  {!x.course ? <Face p={x} /> : <span className="code tint" data-college={COLLEGES[x.co] || "other"}>{x.s.match(/^[A-Z]+/)?.[0]}</span>}
                  <span>
                    <b>{x.n}</b>
                    <small>{x.course ? code(x.s) : x.d}</small>
                  </span>
                  {x.r == null ? <small>No ratings</small> : <Score r={x.r} c={x.c} />}
                </li>
              ))}
            </ul>
            {!hits.length && (
              <div className="nohits">
                <b>Nothing matches “{typed}”</b>
                <small>Try a class code like CS 3500, or just a last name.</small>
                {!only && <span onPointerDown={(e) => e.preventDefault()}><Go className="btn" to="/courses">Browse classes</Go><Go className="btn" to="/professors">Browse professors</Go></span>}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function Select({ value, set, label, options, wide }) {
  return (
    <S.Root value={value} onValueChange={set}>
      <S.Trigger className={wide ? "select wide" : "select"} aria-label={label} data-set={value !== options[0][0]}>
        <S.Value />
        <CaretDown weight="bold" />
      </S.Trigger>
      <S.Portal>
        <S.Content className="menu" position="popper" sideOffset={8} collisionPadding={12}>
          <S.Viewport>
            {options.map(([v, name]) => (
              <S.Item key={v} value={v}>
                <S.ItemText>{name}</S.ItemText>
                <S.ItemIndicator><Check weight="bold" /></S.ItemIndicator>
              </S.Item>
            ))}
          </S.Viewport>
        </S.Content>
      </S.Portal>
    </S.Root>
  );
}

// A menu you can tick several things in.
export function Checks({ label, value, set, options }) {
  return (
    <M.Root modal={false}>
      <M.Trigger className="select" data-set={value.length > 0}>
        <span>{label}{value.length > 0 && ` (${value.length})`}</span>
        <CaretDown weight="bold" />
      </M.Trigger>
      <M.Portal>
        <M.Content className="menu checks" sideOffset={8} align="start" collisionPadding={12}>
          {options.map(([v, name]) => (
            <M.CheckboxItem key={v} checked={value.includes(v)} onSelect={(e) => e.preventDefault()} onCheckedChange={(on) => set(on ? [...value, v] : value.filter((x) => x !== v))}>
              {name}
              <i>{value.includes(v) && <Check weight="bold" />}</i>
            </M.CheckboxItem>
          ))}
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

export function Segments({ value, set, options, label }) {
  const id = useId();
  return (
    <div className="segments" role="group" aria-label={label}>
      {options.map(([v, name]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => set(v)}>
          {v === value && <motion.i layoutId={id} transition={{ type: "spring", stiffness: 480, damping: 38 }} />}
          <span>{name}</span>
        </button>
      ))}
    </div>
  );
}

// The five-to-one bars from the ratings summary.
export function Bars({ g }) {
  const total = g?.reduce((a, b) => a + b, 0) || 0;
  return (
    <ul className="bars">
      {(g || []).map((n, i) => (
        <li key={i} aria-label={`${5 - i} stars: ${total ? Math.round((n / total) * 100) : 0}%`}>
          <span>{5 - i}</span>
          <i><motion.b initial={{ width: 0 }} whileInView={{ width: `${total ? (n / total) * 100 : 0}%` }} viewport={{ once: true }} transition={{ duration: 0.9, delay: 0.1 + i * 0.06, ease: [0.2, 0.8, 0.2, 1] }} /></i>
        </li>
      ))}
    </ul>
  );
}

export function Pages({ n, at, set }) {
  if (n < 2) return null;
  const near = [...new Set([1, at - 1, at, at + 1, n])].filter((x) => x >= 1 && x <= n);
  return (
    <nav className="pages" aria-label="Pages">
      <button type="button" aria-label="Previous page" disabled={at === 1} onClick={() => set(at - 1)}><CaretLeft weight="bold" /></button>
      {near.map((x, i) => (
        <span key={x}>
          {i > 0 && x - near[i - 1] > 1 && <em>…</em>}
          <button type="button" aria-current={x === at ? "page" : undefined} onClick={() => set(x)}>{x}</button>
        </span>
      ))}
      <button type="button" aria-label="Next page" disabled={at === n} onClick={() => set(at + 1)}><CaretRight weight="bold" /></button>
    </nav>
  );
}

export function Tray() {
  const all = useAll();
  const list = usePicked().map((s) => all.by["p:" + s]).filter(Boolean);
  return (
    <AnimatePresence>
      {list.length > 0 && (
        <motion.aside className="tray" aria-label="Professors to compare" initial={{ y: 100, x: "-50%" }} animate={{ y: 0, x: "-50%" }} exit={{ y: 120, x: "-50%" }} transition={{ type: "spring", stiffness: 380, damping: 34 }}>
          {list.map((p) => (
            <button key={p.s} type="button" onClick={() => pick(p.s)} aria-label={`Remove ${p.n}`} title={`Remove ${p.n}`}>
              <Face p={p} />
              <X weight="bold" />
            </button>
          ))}
          {list.length > 1 ? <Go className="btn red" to="/compare">Compare {list.length} professors</Go> : <p>Add another to compare</p>}
        </motion.aside>
      )}
    </AnimatePresence>
  );
}

export const Title = ({ children }) => {
  useEffect(() => {
    document.title = children ? `${children} | RateMyHusky` : "RateMyHusky";
  }, [children]);
  return null;
};
export const Missing = ({ what }) => (
  <main className="wrap missing">
    <Title>Not found</Title>
    <h1>We don’t have that {what}</h1>
    <p>The link may be old or mistyped.</p>
    <Go className="btn red" to="/professors">Browse professors</Go>
  </main>
);
export { plural, useSaved, useSavedClasses };
