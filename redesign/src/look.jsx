// Scores and standings.
import { code, f1, plural, useAll } from "./data";

// A rating: a plain number, grey under ten ratings, red under 3. The same everywhere.
export const Score = ({ r, c }) =>
  r == null ? null : (
    <span className="score-box" title={c < 10 ? "Fewer than 10 ratings" : undefined} data-level={c < 10 ? "few" : f1(r) < 3 ? "poor" : "plain"} aria-label={`${f1(r)} out of 5`}>{f1(r)}</span>
  );

export const dept = (d) => (d === "Grad Engineering - Multidiscpl" ? "Graduate Engineering" : d);
export const Place = ({ p }) => <small className="place">{p.top ? <><b>Top {p.top}%</b> in {dept(p.d)}</> : dept(p.d)}</small>;
export const count = (n) => `${n > 0 && n < 10 ? "Only " : ""}${plural(n || 0, "rating")}`;

// Keeps "CS 3000" on one line.
const whole = (k) => code(k).replace(" ", "\u00a0");

// The classes a professor is teaching next, by code.
export function Teaches({ p, n = 2, first }) {
  const { term } = useAll();
  if (!term || !p.nx?.length) return null;
  // Whatever was searched for goes first, so it can't be the one left out.
  const list = first ? [...p.nx].sort((a, b) => first.has(b) - first.has(a)) : p.nx;
  return <small className="teaches"><b>{term}:</b> {list.length > n ? `${list.slice(0, n - 1).map(whole).join(", ")} and ${list.length - n + 1} more` : list.map(whole).join(", ")}</small>;
}
