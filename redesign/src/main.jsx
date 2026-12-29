import { Component, Suspense, useEffect, useLayoutEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes, useLocation, useNavigationType } from "react-router-dom";
import "@fontsource-variable/figtree";
import "./style.css";
import { MotionConfig } from "motion/react";
import { Heart, Scales } from "@phosphor-icons/react";
import { Finder, Go, Missing, ThemeButton, Tray, arrive, useGo, usePicked } from "./ui";
import Home from "./Home";
import Catalog, { Saved } from "./Catalog";
import Professor from "./Professor";
import Course from "./Course";
import Compare from "./Compare";
import Rate from "./Rate";
import Lucky from "./Lucky";
import Legal from "./Legal";
import Paws from "./Paws";
import { Account, Feedback, Footer, SignIn } from "./Modals";

class Guard extends Component {
  state = {};
  static getDerivedStateFromError = (error) => ({ error });
  componentDidUpdate(was) {
    if (this.state.error && was.at !== this.props.at) this.setState({ error: null });
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <main className="wrap missing">
        <h1>Couldn’t load this</h1>
        <p>The local backend may not be running. Start it with local-db/start.sh, then reload.</p>
      </main>
    );
  }
}

function Nav() {
  const { pathname } = useLocation();
  const go = useGo();
  const n = usePicked().length;
  useEffect(() => {
    let was = scrollY;
    const on = () => {
      const y = Math.max(0, scrollY);
      if (Math.abs(y - was) < 8) return;
      document.documentElement.dataset.going = y > was && y > 140 ? "down" : "up";
      was = y;
    };
    addEventListener("scroll", on, { passive: true });
    return () => removeEventListener("scroll", on);
  }, []);
  const at = (to) => (pathname === to ? "page" : undefined);
  return (
    <header className="nav">
      <div className="wrap">
        <Go to="/" className="logo"><span>Rate</span>MyHusky</Go>
        <nav className="tabs">
          <Go to="/professors" aria-current={at("/professors")}>Professors</Go>
          <Go to="/courses" aria-current={at("/courses")}>Classes</Go>
          <Go to="/rate" aria-current={at("/rate")}>Rate</Go>
        </nav>
        {!["/", "/professors", "/courses"].includes(pathname) && <Finder label="Search professors and classes" placeholder="Professor or class" onPick={(x) => go(x.to)} />}
        <nav className="mine">
          <Go to="/compare" className={n ? undefined : "idle"} aria-current={at("/compare")} aria-label="Compare"><Scales /><span>Compare</span>{n > 0 && <em>{n}</em>}</Go>
          <Go to="/saved" aria-current={at("/saved")} aria-label="Saved"><Heart /><span>Saved</span></Go>
          <ThemeButton />
          <Account />
        </nav>
      </div>
    </header>
  );
}

function Pages() {
  const { pathname } = useLocation();
  const how = useNavigationType();
  useLayoutEffect(() => {
    if (how !== "POP") scrollTo(0, 0);
    arrive();
  }, [pathname]);
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/professors" element={<Catalog key="p" kind="pros" />} />
      <Route path="/courses" element={<Catalog key="c" kind="courses" />} />
      <Route path="/professor/:slug" element={<Professor />} />
      <Route path="/class/:code" element={<Course />} />
      <Route path="/compare" element={<Compare />} />
      <Route path="/saved" element={<Saved />} />
      <Route path="/rate" element={<Rate />} />
      <Route path="/lucky" element={<Lucky />} />
      {["/faq", "/terms", "/privacy"].map((p) => <Route key={p} path={p} element={<Legal />} />)}
      <Route path="*" element={<Missing what="page" />} />
    </Routes>
  );
}

function App() {
  const { pathname } = useLocation();
  return (
    <Guard at={pathname}>
      <Suspense fallback={<div className="wait" role="status" aria-label="Loading" />}>
        <Nav />
        <Pages />
        {!["/compare", "/rate", "/faq", "/terms", "/privacy", "/lucky"].includes(pathname) && <Tray />}
        {pathname !== "/rate" && <Footer />}
        {pathname !== "/rate" && <Paws />}
        <SignIn />
        <Feedback />
      </Suspense>
    </Guard>
  );
}

createRoot(document.getElementById("root")).render(
  <MotionConfig reducedMotion="user">
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </MotionConfig>,
);
