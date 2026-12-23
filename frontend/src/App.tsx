import { lazy, Suspense, useEffect, useRef } from 'react';
import type { ComponentType } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation, useNavigationType } from 'react-router-dom';
import { SpeedInsights } from '@vercel/speed-insights/react';
import { AuthProvider } from './context/AuthContext';
import { BookmarksProvider } from './context/BookmarksContext';
import Homepage from './pages/Homepage';
import Professor from './pages/Professor';
import ProfessorCatalog from './pages/ProfessorCatalog';
import Courses from './pages/Courses';
import Course from './pages/Course';
import Departments from './pages/Departments';
import Department from './pages/Department';
import NotFound from './pages/NotFound';
import Navbar from './components/Navbar';
import FeedbackTab from './components/FeedbackTab';
import AskWidget from './components/AskWidget';
import ErrorBoundary from './components/ErrorBoundary';
import { ASK_ENABLED, RATE_ENABLED } from './config';
import { clearTranscript } from './utils/askWidget';
import './App.css';

// Route-level code splitting for the cold routes (rate, compare, bookmarks, legal, FAQ). The pages
// people land on from search (professor, course, department, catalogs) stay in the entry chunk: a
// lazy landing page costs an extra round trip before it can render, and each chunk is one more
// request against the CDN limit.
//
// A deploy replaces the hashed chunk files, so a tab opened before it can fail to fetch one (the old
// file is gone and returns 404). Retry once in place for a dropped request; if that fails and the
// browser is online, reload once to pick up the new build. The sessionStorage flag stops a reload
// loop if the failure is something else, and offline we skip the reload (it would land on Chrome's
// "No internet" page instead of the in-app error screen).
const RELOAD_KEY = 'rmh-chunk-reload';
// Storage can be blocked; with no flag to read, treat it as "already reloaded" so we never loop.
const reloadedAlready = () => { try { return !!sessionStorage.getItem(RELOAD_KEY); } catch { return true; } };
const markReloaded = () => { try { sessionStorage.setItem(RELOAD_KEY, '1'); } catch { /* ignore */ } };
const clearReloaded = () => { try { sessionStorage.removeItem(RELOAD_KEY); } catch { /* ignore */ } };

function lazyPage(load: () => Promise<{ default: ComponentType }>) {
  // React.lazy caches a rejected promise for good, so after a failure we swap in a fresh lazy
  // component: the next visit to the route fetches the chunk again instead of re-throwing.
  const factory = async () => {
    try {
      let mod;
      try {
        mod = await load();
      } catch {
        mod = await load();
      }
      clearReloaded();
      return mod;
    } catch (err) {
      if (navigator.onLine && !reloadedAlready()) {
        markReloaded();
        window.location.reload();
        return new Promise<never>(() => {});
      }
      Inner = lazy(factory);
      throw err;
    }
  };
  let Inner = lazy(factory);
  return function LazyPage() {
    return <Inner />;
  };
}

const Compare = lazyPage(() => import('./pages/Compare'));
const Rate = lazyPage(() => import('./pages/Rate'));
const Bookmarks = lazyPage(() => import('./pages/Bookmarks'));
const Terms = lazyPage(() => import('./pages/Terms'));
const Privacy = lazyPage(() => import('./pages/Privacy'));
const Faq = lazyPage(() => import('./pages/Faq'));

function ScrollToTop() {
  const { pathname } = useLocation();
  const navType = useNavigationType();
  const lastPath = useRef<string | null>(null);
  useEffect(() => {
    if (lastPath.current === pathname) return;
    lastPath.current = pathname;
    const path = pathname.replace(/\/$/, '');
    // Back onto a catalog: useCatalogScroll restores the saved position instead
    if (navType === 'POP' && (path === '/professors' || path === '/courses')) return;
    window.scrollTo(0, 0);
  }, [pathname, navType]);
  return null;
}

// How long a catalog search must stay unchanged before it counts as a search.
const SEARCH_SETTLE_MS = 1500;

// GA page views, one per pathname. Catalog search rewrites ?q= on every key, so the GA stream's
// history-change page views are off (they logged every partial term). Instead the finished term
// goes out as view_search_results once typing settles. The landing page view comes from
// gtag('config') in index.html, which is also what keeps dev and preview hosts silent.
function GaPageViews() {
  const { pathname, search } = useLocation();
  const last = useRef<{ pathname: string; href: string; q: string } | null>(null);
  const pending = useRef<{ term: string; timer: ReturnType<typeof setTimeout> } | null>(null);
  useEffect(() => {
    const href = window.location.origin + pathname + search;   // never the hash: sign-in lands with #auth_token=
    const q = new URLSearchParams(search).get('q')?.trim() ?? '';
    const prev = last.current;
    last.current = { pathname, href, q };
    if (!prev) return;
    const sendSearch = (term: string) => window.gtag?.('event', 'view_search_results', { search_term: term });
    if (pending.current) {
      clearTimeout(pending.current.timer);
      // Leaving the page before the term settled still counts it.
      if (prev.pathname !== pathname) sendSearch(pending.current.term);
      pending.current = null;
    }
    if (prev.pathname !== pathname) {
      window.gtag?.('event', 'page_view', { page_location: href, page_referrer: prev.href, page_title: document.title });
    } else if (q && q !== prev.q) {
      pending.current = { term: q, timer: setTimeout(() => { pending.current = null; sendSearch(q); }, SEARCH_SETTLE_MS) };
    }
  }, [pathname, search]);
  return null;
}


function App() {
  return (
    <AuthProvider>
      <BookmarksProvider>
        <Router>
          <ScrollToTop />
          <GaPageViews />
          <Navbar />
          <ErrorBoundary>
            {/* Adding a route? Add it to SPA_ROUTES in frontend/spaRoutes.ts too, or crawlers get a 404 for it (npm run test:routes catches a miss). */}
            <Suspense fallback={<div className="course-page" aria-busy="true" />}>
            <Routes>
              <Route path="/" element={<Homepage />} />
              <Route path="/professors" element={<ProfessorCatalog />} />
              <Route path="/professors/:slug" element={<Professor />} />
              <Route path="/courses" element={<Courses />} />
              <Route path="/courses/:code" element={<Course />} />
              <Route path="/departments" element={<Departments />} />
              <Route path="/departments/:slug" element={<Department />} />
              <Route path="/compare" element={<Compare />} />
              <Route path="/bookmarks" element={<Bookmarks />} />
              {RATE_ENABLED && <Route path="/rate" element={<Rate />} />}
              <Route path="/account" element={<Navigate to="/bookmarks" replace />} />
              <Route path="/account/bookmarks" element={<Navigate to="/bookmarks" replace />} />
              <Route path="/terms" element={<Terms />} />
              <Route path="/privacy" element={<Privacy />} />
              <Route path="/faq" element={<Faq />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
            </Suspense>
          </ErrorBoundary>
          <FeedbackTab />
          {ASK_ENABLED && (
            // A widget crash removes the widget, not the page, and drops the saved transcript
            // so the next load doesn't replay whatever crashed it.
            <ErrorBoundary fallback={null} onError={clearTranscript}>
              <AskWidget />
            </ErrorBoundary>
          )}
        </Router>
        {/* Pageviews are counted by GA; Speed Insights reports from a quarter of page
            loads, since every report is a request against Vercel's monthly CDN limit. */}
        <SpeedInsights sampleRate={0.25} />
      </BookmarksProvider>
    </AuthProvider>
  );
}

export default App;
