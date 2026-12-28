/** GA page views and catalog searches for in-app navigation. The landing page view comes from
 *  gtag('config') in index.html. Page views go out one per pathname; a search goes out once its
 *  term is finished, because the catalogs rewrite ?q= on every key. */

// How long a catalog search must stay unchanged before it counts as a search.
export const SEARCH_SETTLE_MS = 1500;
// Detail pages set their title once their data loads, so a page view waits for it, up to the limit.
export const TITLE_POLL_MS = 100;
export const TITLE_WAIT_MS = 5000;

type Timer = ReturnType<typeof setTimeout>;
type Search = { term: string; href: string; title: string };

/** `defaultTitle` is index.html's own title, which shows while a page is still loading. */
export function createGaTracker(
  send: (event: string, params: Record<string, string>) => void,
  getTitle: () => string,
  defaultTitle: string,
) {
  let last: { pathname: string; href: string; q: string } | null = null;
  let view: { href: string; referrer: string; term: string; timer?: Timer } | null = null;
  let search: (Search & { timer: Timer; deleted: boolean }) | null = null;
  let counted = '';   // the last term sent, or the one Back/Forward returned to

  const sendSearch = (s: Search) => {
    counted = s.term;
    send('view_search_results', { search_term: s.term, page_location: s.href, page_title: s.title });
  };

  const sendView = (title: string) => {
    if (!view) return;
    const { href, referrer, term, timer } = view;
    clearTimeout(timer);
    view = null;
    send('page_view', { page_location: href, page_referrer: referrer, page_title: title });
    if (term) sendSearch({ term, href, title });
  };

  const waitForTitle = (waited: number) => {
    if (!view) return;
    view.timer = setTimeout(() => {
      const now = waited + TITLE_POLL_MS;
      if (getTitle() !== defaultTitle || now >= TITLE_WAIT_MS) sendView(getTitle());
      else waitForTitle(now);
    }, TITLE_POLL_MS);
  };

  const flushSearch = (settled = false) => {
    if (!search) return;
    clearTimeout(search.timer);
    // Left while deleting a counted term: what remains of it is not a search.
    if (settled || !search.deleted || !counted.startsWith(search.term)) sendSearch(search);
    search = null;
  };

  return {
    /** Call on every URL change. `isPop` is Back/Forward, which doesn't repeat a search. */
    navigate(origin: string, pathname: string, urlSearch: string, isPop: boolean) {
      const href = origin + pathname + urlSearch;   // never the hash: sign-in lands with #auth_token=
      const q = new URLSearchParams(urlSearch).get('q')?.trim() ?? '';
      const prev = last;
      last = { pathname, href, q };
      if (!prev) return;
      if (prev.pathname !== pathname) {
        // Leaving before the term settled still counts it, on the page it was typed on.
        flushSearch();
        // Left before its title loaded; the current title belongs to the next page.
        sendView(defaultTitle);
        if (isPop) counted = q;
        view = { href, referrer: prev.href, term: isPop ? '' : q };
        waitForTitle(0);
      } else if (q !== prev.q) {
        // Only a new term restarts the wait: a sort, filter or trailing space leaves it running.
        // Back/Forward leaves a waiting term just like a page change does, so it still counts.
        if (isPop) {
          flushSearch();
          counted = q;
        } else {
          if (search) clearTimeout(search.timer);
          search = q ? {
            term: q, href, title: getTitle(), deleted: prev.q.startsWith(q),
            timer: setTimeout(() => flushSearch(true), SEARCH_SETTLE_MS),
          } : null;
        }
      }
    },
    /** The tab is closing or leaving the site: send whatever is still waiting. */
    flush() {
      sendView(getTitle());
      flushSearch();
    },
  };
}
