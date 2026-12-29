import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import Faq from "./live/pages/Faq.tsx";
import Terms from "./live/pages/Terms.tsx";
import Privacy from "./live/pages/Privacy.tsx";
import { useGo } from "./ui";

const PAGES = { "/faq": [Faq, "FAQ"], "/terms": [Terms, "Terms"], "/privacy": [Privacy, "Privacy"] };

export default function Legal() {
  const { pathname } = useLocation();
  const go = useGo();
  const [Page, name] = PAGES[pathname];
  useEffect(() => {
    document.title = `${name} | RateMyHusky`;
    // A link to one question opens its answer.
    const asked = location.hash && document.getElementById(location.hash.slice(1));
    if (asked?.tagName === "DETAILS") asked.open = true;
  }, [name]);
  // The copied pages use plain links for some addresses; keep those inside the app.
  const click = (e) => {
    const a = e.target.closest("a[href^='/']");
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey) return;
    e.preventDefault();
    go(a.getAttribute("href"));
  };
  return (
    <div className="legal" onClick={click}>
      <Page />
    </div>
  );
}
