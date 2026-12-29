// The new look's page headers and fact strips, shared by the professor and class pages.
import { COLLEGES, code, f1, nf, plural } from "./data";
import { Face, Go, Stars } from "./ui";

export const tint = (college) => COLLEGES[college] || "other";

// A college-coloured header: picture, title, actions, and the rating as the biggest thing on it.
export function Header({ college, art, over, title, children, r, c, rank, scope }) {
  return (
    <section className="lead tint" data-college={tint(college)}>
      <div className="art">{art}</div>
      <div className="say">
        <p className="over">{over}</p>
        <h1 data-long={title.length > 38 || undefined}>{title}</h1>
        {children}
      </div>
      <div className="big-score">
        {r == null ? <small>No ratings yet</small> : (
          <>
            <b>{f1(r)}</b>
            <Stars n={r} />
            <small>{plural(c, "rating")}{scope && <><br />{scope}</>}</small>
            {rank && <em>{rank}</em>}
          </>
        )}
      </div>
    </section>
  );
}

export const Facts = ({ list }) => (
  <dl className="facts">
    {list.filter(Boolean).map(([name, value, note]) => (
      <div key={name}><dt>{name}</dt><dd>{value}</dd><small>{note}</small></div>
    ))}
  </dl>
);

export const Cast = ({ list }) => <span className="cast">{list.slice(0, 3).map((p) => <Face key={p.s} p={p} />)}</span>;

export const Coming = ({ label, codes }) => (
  <p className="coming"><span>{label}</span>{codes.map((k) => <Go key={k} to={`/class/${k}`}>{code(k)}</Go>)}</p>
);
export { f1, nf };
