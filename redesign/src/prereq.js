// Turns the catalog's requirement text into groups people can read.
// "A with a minimum grade of D- ; (B or C)" becomes { and: [A, { or: [B, C] }] }. ";" means "and".
// D- is just passing, so only stricter grades are kept. Returns null if the text isn't in that form.
export function parseNeeds(text) {
  // Case matters: "OR 6205" is an Operations Research class, not the word "or".
  const tokens = text.match(/\(may be taken concurrently\)|\((?:Undergraduate|Graduate)\)|with a minimum grade of [A-F][+-]?|[();]|\b(?:and|or)\b|[^();]+?(?=\s*(?:\(may be|\((?:Undergraduate|Graduate)\)|with a minimum|[();]|\band\b|\bor\b|$))/g)?.map((t) => t.trim()).filter(Boolean);
  if (!tokens) return null;
  let i = 0;
  const join = (kind, parts) => {
    const flat = parts.flatMap((p) => p[kind] || [p]);
    const seen = new Map();
    for (const p of flat) {
      const k = p.name ? p.name + (p.level || "") : JSON.stringify(p);
      const was = seen.get(k);
      // The same class listed twice with different grades: in a choice, the lower bar is the real one.
      if (!was) seen.set(k, p);
      else if (p.name && kind === "or" && rank(p.grade) < rank(was.grade)) seen.set(k, p);
    }
    const list = [...seen.values()];
    return list.length === 1 ? list[0] : { [kind]: list };
  };
  const one = () => {
    if (tokens[i] === "(") {
      i++;
      const inner = any();
      if (tokens[i++] !== ")") throw 0;
      return inner;
    }
    const name = tokens[i++];
    if (!name || /^(?:[);]|and|or|with a min.*|\(may.*)$/.test(name)) throw 0;
    const leaf = { name };
    for (; /^\((?:may|under|grad)|^with a min/i.test(tokens[i] || ""); i++) {
      if (/^\(may/.test(tokens[i])) leaf.together = true;
      else if (tokens[i][0] === "(") leaf.level = tokens[i].slice(1, -1).toLowerCase();
      else leaf.grade = tokens[i].split(" ").at(-1);
    }
    if (leaf.grade === "D-" || !leaf.grade) delete leaf.grade;
    return leaf;
  };
  const every = () => {
    const parts = [one()];
    while (tokens[i] === ";" || tokens[i] === "and") i++, parts.push(one());
    return join("and", parts);
  };
  const any = () => {
    const parts = [every()];
    while (tokens[i] === "or") i++, parts.push(every());
    return join("or", parts);
  };
  try {
    const tree = any();
    return i === tokens.length ? tree : null;
  } catch {
    return null;
  }
}
const rank = (g) => (g ? "FDCBA".indexOf(g[0]) * 3 + (g[1] === "+" ? 1 : g[1] === "-" ? -1 : 0) : -9);
