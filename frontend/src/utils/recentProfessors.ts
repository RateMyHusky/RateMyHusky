// The professors this browser viewed most recently, suggested on the /rate form's first question.
export interface RecentProfessor { slug: string; name: string; department: string | null }

export const RECENT_KEY = 'rmh_recent_professors';
// One more than is shown, so leaving out a rated one can still fill the list.
const KEEP = 6;
const SHOW = 5;

export function loadRecent(): RecentProfessor[] {
  try {
    const list: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]');
    if (!Array.isArray(list)) return [];
    return list.flatMap((p) => (p && typeof p.slug === 'string' && typeof p.name === 'string'
      ? [{ slug: p.slug, name: p.name, department: typeof p.department === 'string' ? p.department : null }]
      : []));
  } catch {
    return [];
  }
}

export function rememberProfessor(p: RecentProfessor): void {
  try {
    const list = [p, ...loadRecent().filter((x) => x.slug !== p.slug)].slice(0, KEEP);
    localStorage.setItem(RECENT_KEY, JSON.stringify(list));
  } catch { /* storage unavailable: no suggestions */ }
}

export function clearRecent(): void {
  try {
    localStorage.removeItem(RECENT_KEY);
  } catch { /* storage unavailable */ }
}

export const recentToRate = (list: RecentProfessor[], rated: string[]): RecentProfessor[] =>
  list.filter((p) => !rated.includes(p.slug)).slice(0, SHOW);
