import { useState } from "react";
import { useLocation } from "react-router-dom";
import { Dialog as D, DropdownMenu as M } from "radix-ui";
import { CheckCircle, GoogleLogo, SignOut, UserCircle, X } from "@phosphor-icons/react";
import { api, askSignIn, askingToSignIn, feedback, openFeedback, session, signIn, signOut, useUser } from "./account";
import { Go, Select, useGo, ThemeButton } from "./ui";

export function Sheet({ open, close, title, children }) {
  return (
    <D.Root open={open} onOpenChange={(o) => !o && close()}>
      <D.Portal>
        <D.Overlay className="veil" />
        <D.Content className="sheet" aria-describedby={undefined}>
          <D.Close className="shut" aria-label="Close"><X weight="bold" /></D.Close>
          <D.Title asChild><h2>{title}</h2></D.Title>
          {children}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

export function SignIn() {
  const why = askingToSignIn.use();
  const [name, setName] = useState("dev");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    const problem = await signIn(name.trim().toLowerCase() || "dev");
    setBusy(false);
    setError(problem || "");
    if (!problem) askingToSignIn.set(null);
  };
  return (
    <Sheet open={!!why} close={() => askingToSignIn.set(null)} title={why || ""}>
      <p className="sub">Only husky.neu.edu accounts can rate, ask and sync saves.</p>
      <form className="form" onSubmit={submit}>
        <label>
          <span>Test account name</span>
          <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />
        </label>
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn red" disabled={busy}><GoogleLogo weight="bold" /> Continue as this account</button>
        <small>This mock skips Google. The live site sends you to your husky Google sign-in.</small>
      </form>
    </Sheet>
  );
}

export function Account() {
  const user = useUser();
  const go = useGo();
  if (!user)
    return (
      <button type="button" className="signin" aria-label="Sign in" onClick={() => askSignIn()}>
        <UserCircle />
        <span>Sign in</span>
      </button>
    );
  return (
    <M.Root modal={false}>
      <M.Trigger className="who-am-i" aria-label={`Signed in as ${user.name}`}>{user.name[0]}</M.Trigger>
      <M.Portal>
        <M.Content className="menu acct" align="end" sideOffset={8}>
          <p><b>{user.name}</b><small>{user.email}</small></p>
          <M.Item onSelect={() => go("/saved")}>Saved</M.Item>
          <M.Item onSelect={() => go("/rate")}>Rate a professor</M.Item>
          <M.Item onSelect={signOut}>Sign out <SignOut /></M.Item>
        </M.Content>
      </M.Portal>
    </M.Root>
  );
}

const TYPES = [
  ["bug", "Bug report"],
  ["incorrectdata", "Wrong or missing data"],
  ["general", "Idea or general feedback"],
  ["reviewreport", "Report a review"],
  ["professor", "Data deletion (professors)"],
  ["datadeletion", "Account deletion"],
  ["optout", "Opt out of data collection"],
  ["banappeal", "Ask ban appeal"],
];
const NEEDS_EMAIL = ["professor", "datadeletion", "optout", "banappeal"];

export function Feedback() {
  const preset = feedback.use();
  return (
    <Sheet open={!!preset} close={() => feedback.set(null)} title={preset?.title || "Send feedback"}>
      {preset && <FeedbackForm preset={preset} />}
    </Sheet>
  );
}

function FeedbackForm({ preset }) {
  const user = useUser();
  const [type, setType] = useState(preset.type || "bug");
  const [text, setText] = useState(preset.text || "");
  const [email, setEmail] = useState("");
  const [state, setState] = useState("");
  const [error, setError] = useState("");
  const signedOut = ["datadeletion", "optout"].includes(type) && !user;
  const need = NEEDS_EMAIL.includes(type);
  const submit = async (e) => {
    e.preventDefault();
    if (!text.trim()) return setError("Tell us what happened.");
    if (need && !email.trim()) return setError("We need an email to reply to for this.");
    setState("busy");
    const r = await api("/api/feedback", {
      method: "POST",
      body: { feedbackType: type, description: text.trim(), email: email.trim(), accountSub: session() || "" },
    });
    setState(r.ok ? "sent" : "");
    setError(r.ok ? "" : r.data?.error || "Couldn’t send that. Try again.");
  };
  if (state === "sent")
    return (
      <div className="done" role="status">
        <CheckCircle weight="fill" />
        <p>Sent. Thank you.</p>
        <button type="button" className="btn" onClick={() => feedback.set(null)}>Close</button>
      </div>
    );
  return (
    <form className="form" onSubmit={submit} noValidate>
      <Select wide label="What is it about?" value={type} set={setType} options={TYPES} />
      {type === "professor" && <p className="sub">Use your Northeastern email. We confirm with you there before changing or removing anything.</p>}
      <label>
        <span>What should we know?</span>
        <textarea rows={5} maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <label>
        <span>Email{need ? "" : " (optional)"}</span>
        <input type="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      {error && <p className="err" role="alert">{error}</p>}
      {signedOut ? (
        <button type="button" className="btn red" onClick={() => askSignIn("Sign in so we know which account")}>Sign in first</button>
      ) : (
        <button className="btn red" disabled={state === "busy"}>{state === "busy" ? "Sending…" : "Send"}</button>
      )}
    </form>
  );
}

export function Footer() {
  const { pathname } = useLocation();
  const write = () => openFeedback({ text: pathname === "/" ? "" : `Page: ${pathname}\n\n` });
    return (
      <footer className="foot">
        <div className="wrap">
          <div className="sign"><b className="logo"><span>Rate</span>MyHusky</b><p>Made by Northeastern students. Not affiliated with the university.</p><div className="foot-theme"><ThemeButton /> <span>Light or dark</span></div></div>
          <nav aria-label="Explore"><h3>Explore</h3><Go to="/professors">Professors</Go><Go to="/courses">Classes</Go><Go to="/compare">Compare</Go><Go to="/lucky">Feeling lucky</Go></nav>
          <nav aria-label="Take part"><h3>Take part</h3><Go to="/rate">Rate a professor</Go><button type="button" onClick={write}>Send feedback</button></nav>
          <nav aria-label="About"><h3>About</h3><Go to="/faq">FAQ</Go><Go to="/terms">Terms</Go><Go to="/privacy">Privacy</Go></nav>
        </div>
      </footer>
    );
}
