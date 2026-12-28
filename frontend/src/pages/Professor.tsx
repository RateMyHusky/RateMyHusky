import { useState, useEffect, useRef, useCallback, useMemo, useLayoutEffect } from 'react';
import { useParams, Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import Footer from '../components/Footer';
import NotFound from './NotFound';
import LoadError from '../components/LoadError';
import Dropdown from '../components/Dropdown';
import StarRating from '../components/StarRating';
import RatingBar from '../components/RatingBar';
import Breadcrumbs from '../components/Breadcrumbs';
import Seo from '../components/Seo';
import { fetchProfessorFull, fetchProfessorTags } from '../api/api';
import type { ProfessorTag } from '../api/api';
import { tagLabel } from '../utils/tagLabels';
import type { ProfessorPage, ProfessorCourse, RatingDistribution, RedditMention, TeachingAward } from '../api/api';
import { RATE_ENABLED, SHOW_SURVEY_STATS } from '../config';
import { relativeTerm, seasonYear, termSortKey } from '../utils/termUtils';
import { isPinned, pinnedFirst, pinClickKey } from '../utils/askPinMatch';
import { professorRedirect } from '../utils/professorRedirect';
import { photoThumb, thumbOnError } from '../utils/photoThumb';
import BookmarkButton from '../components/BookmarkButton';
import FitText from '../components/FitText';
import RatePopup from '../components/RatePopup';
import ProfilePopup from '../components/ProfilePopup';
import { useProfileStatus } from '../hooks/useProfileStatus';
import { usePageViewTracking } from '../hooks/usePageViewTracking';
import type { RateGate } from '../utils/profilePrompt';
import { defaultTab, filterByCourses, reportDescription, type ReviewTab } from './professor/studentReviews';
import { rateHref, loadState, hasRated } from '../utils/ratePrompt';
import { rememberProfessor } from '../utils/recentProfessors';
import { lastName } from './rate/rateFlow';
import { useDialog } from '../utils/useDialog';
import neuIcon from '../assets/neu-circle-icon.png';
import './Professor.css';

/* ───────── animated number counter ───────── */
const AnimatedNumber = ({
  value, decimals = 2, suffix = '',
}: { value: number | null; decimals?: number; suffix?: string }) => {
  const [display, setDisplay] = useState(value === null ? '—' : '0' + suffix);
  const hasAnimated = useRef(false);
  const prevValue = useRef<number | null>(null);
  const ref = useRef<HTMLSpanElement>(null);

  const animate = useCallback((from: number, to: number) => {
    const duration = 1000;
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      const current = from + (to - from) * eased;
      setDisplay(current.toFixed(decimals) + suffix);
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }, [decimals, suffix]);

  useEffect(() => {
    if (value === null) {
      prevValue.current = null;
      return;
    }
    if (!hasAnimated.current) return;
    if (prevValue.current !== value) {
      animate(prevValue.current || 0, value);
      prevValue.current = value;
    }
  }, [value, animate]);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(([e]) => { 
      if (e.isIntersecting && !hasAnimated.current && value !== null) { 
        hasAnimated.current = true;
        animate(0, value);
        prevValue.current = value;
        obs.disconnect(); 
      } 
    }, { threshold: 0.5 });
    obs.observe(el);
    return () => obs.disconnect();
  }, [animate, value]);

  return <span ref={ref}>{display}</span>;
};

/* ───────── term collapse chevron ───────── */
const TermCollapseChevron = () => {
  const ref = useRef<SVGSVGElement>(null);
  const [hasLeftSibling, setHasLeftSibling] = useState(false);

  useLayoutEffect(() => {
    const svg = ref.current;
    if (!svg) return;
    const wrapper = svg.parentElement;
    if (!wrapper) return;
    const check = () => {
      const prev = wrapper.previousElementSibling as HTMLElement | null;
      if (prev) {
        const wTop = wrapper.getBoundingClientRect().top;
        const prevTop = prev.getBoundingClientRect().top;
        setHasLeftSibling(Math.abs(prevTop - wTop) < 5);
      } else {
        setHasLeftSibling(false);
      }
    };
    check();
    const frame = requestAnimationFrame(check);
    const container = wrapper.parentElement;
    const ro = container ? new ResizeObserver(check) : null;
    if (container && ro) ro.observe(container);
    return () => { ro?.disconnect(); cancelAnimationFrame(frame); };
  });

  return hasLeftSibling ? (
    <svg ref={ref} className="prof-term-chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><polyline points="15 18 9 12 15 6" /></svg>
  ) : (
    <svg ref={ref} className="prof-term-chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><polyline points="18 15 12 9 6 15" /></svg>
  );
};

/* ───────── sort / filter options ───────── */
const sortOptions = [
  { value: 'newest', label: 'Newest First' },
  { value: 'oldest', label: 'Oldest First' },
  { value: 'highest', label: 'Highest Rated' },
  { value: 'lowest', label: 'Lowest Rated' },
];

const redditSentimentOptions = [
  { value: 'all', label: 'All Sentiment' },
  { value: 'positive', label: 'Positive' },
  { value: 'neutral', label: 'Neutral' },
  { value: 'negative', label: 'Negative' },
];

// Strictly extract "Season Year" from messy term titles
const cleanTerm = (t: string): string => {
  // Match terms like "Fall 2025", "Fall A 2025", "Summer 2 2025"
  // Match terms like "Fall 2025", "Fall A 2025", "Summer 2 2025", "Summer Full 2025"
  const fullMatch = t.match(/(Spring|Fall|Summer|Winter)\s*(Full|[A-Z]|\d)?\s*(20\d{2})/i);
  if (fullMatch) {
    const season = fullMatch[1].charAt(0).toUpperCase() + fullMatch[1].slice(1).toLowerCase();
    const modifier = (fullMatch[2] ?? '').trim();
    const year = fullMatch[3];
    return modifier ? `${season} ${modifier} ${year}` : `${season} ${year}`;
  }
  const seasonMatch = t.match(/(Spring|Fall|Summer|Winter)/i);
  if (!seasonMatch) return t.trim();
  const season = seasonMatch[1].charAt(0).toUpperCase() + seasonMatch[1].slice(1).toLowerCase();
  // Fallback: extract year from 6-digit term codes like "202130" → "2021"
  const termCodeMatch = t.match(/(20\d{2})\d{2}/);
  if (termCodeMatch) return `${season} ${termCodeMatch[1]}`;
  return season;
};

const formatReviewDate = (dateStr: string) => {
  if (!dateStr) return '';
  // Convert "2022-12-11 18:36:58 +0000 UTC" to "2022-12-11T18:36:58Z"
  const normalized = dateStr.replace(' +0000 UTC', '').replace(' ', 'T') + 'Z';
  const date = new Date(normalized);
  if (isNaN(date.getTime())) return dateStr;
  return date.toLocaleDateString('en-US', {
    month: 'long',
    day: 'numeric',
    year: 'numeric'
  });
};

const GRADE_ORDER = ['A','A-','B+','B','B-','C+','C','C-','D+','D','D-','F','W','WF','P','NP','I'];
const GRADE_COLORS: Record<string, string> = {
  'A':'#27ae60','A-':'#66bd63',
  'B+':'#a6d96a','B':'#d4e858','B-':'#fee08b',
  'C+':'#fdae61','C':'#f39c12','C-':'#e67e22',
  'D+':'#e74c3c','D':'#d73027','D-':'#c0392b',
  'F':'#a50026','W':'#7f8c8d','WF':'#636e72','P':'#2980b9','NP':'#8e44ad','I':'#999',
};

/* ───────── near-duplicate detection ───────── */
function normalizeText(s: string): string {
  return s.toLowerCase().replace(/\s+/g, ' ').trim();
}

function deduplicateByText<T>(items: T[], getText: (item: T) => string): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of items) {
    const raw = getText(item);
    if (!raw.trim()) { result.push(item); continue; }
    // Use a truncated normalized form as a fingerprint — catches exact and near-exact dupes
    const norm = normalizeText(raw);
    // Check exact match first
    if (seen.has(norm)) continue;
    // Check prefix-based match (catches 95%+ similar: same text with minor trailing differences)
    const prefix = norm.slice(0, Math.floor(norm.length * 0.9));
    let isDupe = false;
    for (const s of seen) {
      if (s.startsWith(prefix) || norm.startsWith(s.slice(0, Math.floor(s.length * 0.9)))) {
        // Confirm length similarity (within 10%)
        const ratio = Math.min(s.length, norm.length) / Math.max(s.length, norm.length);
        if (ratio >= 0.9) { isDupe = true; break; }
      }
    }
    if (!isDupe) {
      seen.add(norm);
      result.push(item);
    }
  }
  return result;
}

/* Display names for summary.bySource keys; an unlisted source shows its key. */
const SOURCE_LABELS: Record<string, string> = { rmp: 'RMP', survey: 'RMH' };

/* A review's course as the backend groups it (whitespace stripped, uppercased); codes the backend rejects never appear in courses[]. */
const courseCode = (raw: string) => raw.replace(/\s+/g, '').toUpperCase();

// Links built from scraped data: absolute http(s) only, so a javascript:/data: URL
// in the data can never become a clickable href.
const safeHttpUrl = (url: string | null | undefined): string | undefined => {
  if (!url) return undefined;
  try {
    return ['http:', 'https:'].includes(new URL(url).protocol) ? url : undefined;
  } catch { return undefined; }
};

const STARS = ['5', '4', '3', '2', '1'] as const;
const emptyDistribution = (): RatingDistribution => ({ '1': 0, '2': 0, '3': 0, '4': 0, '5': 0 });

const difficultyColor = (d: number) => {
  if (d <= 1.5) return '#27ae60';
  if (d <= 2.5) return '#66bd63';
  if (d <= 3.0) return '#f39c12';
  if (d <= 3.5) return '#e67e22';
  if (d <= 4.0) return '#e74c3c';
  return '#c0392b';
};

/* One chip per award, its years newest first; the chip links to the newest announcement.
   Award names already say who gave them ("CSSH Outstanding Teaching Award"), so the chip
   drops only the trailing "Award". `awards` arrives newest first. */
const groupAwards = (awards: TeachingAward[]) => {
  const groups: { label: string; award: TeachingAward; years: string[] }[] = [];
  for (const a of awards) {
    const g = groups.find(x => x.award.award === a.award);
    if (g) g.years.push(a.yearLabel);
    else groups.push({ label: a.award.replace(/ Award$/, ''), award: a, years: [a.yearLabel] });
  }
  return groups;
};

const COURSES_COLLAPSED_LIMIT = 5;
const MAX_VISIBLE_TERMS = 3;

/* What each review tab has to show, and the RateMyHusky comments held back behind sign-in: defaultTab's inputs. */
const tabCounts = (data: ProfessorPage) => ({
  students: RATE_ENABLED ? (data.sources.survey.reviews ?? []).length : 0,
  rmp: data.sources.rmp.reviews.filter(r => r.comment?.trim()).length,
  reddit: data.redditMentions.length,
});
const lockedCount = (data: ProfessorPage) => RATE_ENABLED ? data.sources.survey.lockedReviews ?? 0 : 0;

const Professor = () => {
  const { slug } = useParams<{ slug: string }>();
  const reviewsRef = useRef<HTMLElement>(null);
  const chartsRef = useRef<HTMLElement>(null);
  const gradesRef = useRef<HTMLDivElement>(null);
  const reviewTabsRef = useRef<HTMLDivElement>(null);
  const rateCardRef = useRef<HTMLDivElement>(null);
  const heroRateRef = useRef<HTMLAnchorElement>(null);
  const imageModalRef = useRef<HTMLDivElement>(null);
  const imageCloseRef = useRef<HTMLButtonElement>(null);

  const [profile, setProfile] = useState<ProfessorPage | null>(null);
  const [loadError, setLoadError] = useState<'not_found' | 'failed' | null>(null);
  const [loading, setLoading] = useState(true);
  const [redditSentiment, setRedditSentiment] = useState('all');
  const [redditSearch, setRedditSearch] = useState('');
  const [visibleRedditMentions, setVisibleRedditMentions] = useState(10);
  const [reviewTab, setReviewTab] = useState<ReviewTab>('rmp');
  const [sortBy, setSortBy] = useState('newest');
  const [visibleReviews, setVisibleReviews] = useState(10);
  const [visibleStudentReviews, setVisibleStudentReviews] = useState(10);
  const [selectedCourses, setSelectedCourses] = useState<Set<string>>(new Set());
  const [activeTag, setActiveTag] = useState<string | null>(null);
  const [showBackToTop, setShowBackToTop] = useState(false);
  const [gradesAnimated, setGradesAnimated] = useState(false);
  const [reviewPillStyle, setReviewPillStyle] = useState({ left: 0, width: 0, opacity: 0 });
  const [isReviewPillReady, setIsReviewPillReady] = useState(false);
  const [showAllCourses, setShowAllCourses] = useState(false);
  const [expandedTerms, setExpandedTerms] = useState<Set<string>>(new Set());
  const [closingTerms, setClosingTerms] = useState<Set<string>>(new Set());
  const [isImageModalOpen, setIsImageModalOpen] = useState(false);
  const [loadedPhoto, setLoadedPhoto] = useState<string | null>(null);

  const location = useLocation();
  const navigate = useNavigate();
  // The slug our own redirect navigated to; its page is already loaded, so the effect skips it once.
  const redirectedTo = useRef<string | null>(null);
  // Ask pins arrive via navigation state from a clicked citation. Keyed by askedAt so a new
  // question replaces old pins; normal navigation (no askPins) leaves this null.
  const [pinnedSources, setPinnedSources] = useState<{ source: string | null; snippet: string }[]>(
    () => {
      const st = location.state as { askPins?: { sources: { source: string | null; snippet: string }[] } } | null;
      return st?.askPins?.sources ?? [];
    }
  );
  // Keyed per citation click (pinClickKey: askedAt + clicked source + snippet + location.key),
  // so with the widget open on this page, clicking [2], [3], or [2] again re-applies each time.
  // Sentinel '' (never a real key) so the apply-pins effect's "already applied" guard is false
  // on first mount and actually performs the tab-switch + scroll. The effect sets this ref to
  // the click's key once it applies.
  const pinnedClickKey = useRef<string>('');
  // Tracks the click we have already scrolled for, so the scroll fires exactly once per click
  // — even though the apply-guard above trips on the effect's second run.
  const scrolledClickKey = useRef<string>('');

  /* ── review pill ── */
  const updateReviewPill = useCallback(() => {
    if (!reviewTabsRef.current) return;
    const activeTab = reviewTabsRef.current.querySelector('.prof-review-tab.active') as HTMLElement;
    if (activeTab) {
      setReviewPillStyle({
        left: activeTab.offsetLeft,
        width: activeTab.offsetWidth,
        opacity: 1
      });
    }
  }, []);

  useLayoutEffect(() => {
    if (!loading) {
      updateReviewPill();
    }
  }, [reviewTab, updateReviewPill, loading]);

  useEffect(() => {
    const container = reviewTabsRef.current;
    if (!container || loading) return;

    updateReviewPill();
    const timer = setTimeout(() => setIsReviewPillReady(true), 150);

    const observer = new ResizeObserver(() => {
      setIsReviewPillReady(false);
      updateReviewPill();
      setTimeout(() => setIsReviewPillReady(true), 50);
    });

    observer.observe(container);
    return () => {
      clearTimeout(timer);
      observer.disconnect();
    };
  }, [updateReviewPill, loading]);

  /* ── load: one round-trip, the same payload for every visitor ── */
  useEffect(() => {
    const skip = redirectedTo.current === slug;
    redirectedTo.current = null;
    if (skip) return;
    if (!slug) { setLoading(false); setLoadError('not_found'); return; }
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    fetchProfessorFull(slug).then((res) => {
      if (cancelled) return;
      if (res.ok) {
        setProfile(res.data);
        const to = professorRedirect(slug, res.data.identity.slug, location.search, location.hash);
        if (to) {
          redirectedTo.current = res.data.identity.slug;
          navigate(to, { replace: true, state: location.state });
        }
        // ?course=CS3100 (the course page's professor table) opens on that course's reviews,
        // when they have rated reviews for it (the ratedCourses test); anything else starts unfiltered.
        const wanted = new URLSearchParams(location.search).get('course')?.toUpperCase();
        const rated = wanted && res.data.courses.some(c => c.code === wanted && c.numRatings > 0);
        setSelectedCourses(rated ? new Set([wanted]) : new Set());
        setActiveTag(null);
        // An Ask citation picks its own tab (the pins effect); otherwise open on the first with entries.
        if (!(location.state as { askPins?: unknown } | null)?.askPins) {
          setReviewTab(defaultTab(tabCounts(res.data), lockedCount(res.data)));
        }
      }
      else setLoadError(res.status === 404 ? 'not_found' : 'failed');
      setLoading(false);
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- location.state and ?course= are read once per load, like the pins effect
  }, [slug]);

  /* ── the rate form suggests recently viewed professors. Plain values, not the profile, so the
     refetch after a sign-out doesn't put back the list Sign Out cleared. ── */
  const { slug: viewedSlug, name: viewedName, department: viewedDept } = profile?.identity ?? {};
  useEffect(() => {
    if (RATE_ENABLED && viewedSlug && viewedName) rememberProfessor({ slug: viewedSlug, name: viewedName, department: viewedDept ?? null });
  }, [viewedSlug, viewedName, viewedDept]);

  /* ── tags: separate request so a slow or missing tags table never holds up the page ── */
  const [tags, setTags] = useState<ProfessorTag[]>([]);
  useEffect(() => {
    if (!slug) return;
    let cancelled = false;
    setTags([]);
    fetchProfessorTags(slug).then((t) => { if (!cancelled) setTags(t); });
    return () => { cancelled = true; };
  }, [slug]);

  /* ── signing in or out on this page: refetch once, so the held-back RateMyHusky comments
     appear on sign-in and leave the page on sign-out. Signing in on a tab with nothing in it
     moves to the first tab that now has entries; a tab with entries is left alone. ── */
  const { user, loading: authLoading } = useAuth();
  const locked = (profile?.sources.survey.lockedReviews ?? 0) > 0;
  const hasRmhComments = (profile?.sources.survey.reviews?.length ?? 0) > 0;
  useEffect(() => {
    if (!slug || authLoading || (user ? !locked : !hasRmhComments)) return;
    let cancelled = false;
    fetchProfessorFull(slug).then((res) => {
      if (cancelled || !res.ok) return;
      setProfile(res.data);
      if (user) {
        const counts = tabCounts(res.data);
        setReviewTab(t => counts[t] > 0 ? t : defaultTab(counts, lockedCount(res.data)));
      }
    });
    return () => { cancelled = true; };
  }, [user, authLoading, slug, locked, hasRmhComments]);

  const reviews = useMemo(() => profile?.sources.rmp.reviews ?? [], [profile]);
  const redditMentions = useMemo(() => profile?.redditMentions ?? [], [profile]);
  const studentReviews = useMemo(() => profile?.sources.survey.reviews ?? [], [profile]);
  const courses = useMemo(() => profile?.courses ?? [], [profile]);
  /* With no reviews, every course filter ends at "No reviews yet", so courses aren't clickable. */
  const canFilter = reviews.length > 0 || studentReviews.length > 0;

  /* ── Ask citation pins: switch to the cited source's tab and scroll to reviews ── */
  useEffect(() => {
    const st = location.state as {
      askPins?: {
        askedAt: number;
        clicked: { source: string | null; snippet: string };
        sources: { source: string | null; snippet: string }[];
      };
    } | null;
    const pins = st?.askPins;
    if (!pins) {
      // Arrived without pins (normal nav / breadcrumb / slug change) — clear any stale pins so
      // a previous question's sources don't ride along and mis-pin rows on this page.
      if (pinnedSources.length > 0) {
        setPinnedSources([]);
        pinnedClickKey.current = '';
        scrolledClickKey.current = '';
      }
      return;
    }

    // Apply the pins + tab switch once per citation click.
    const clickKey = pinClickKey(pins, location.key);
    if (clickKey !== pinnedClickKey.current) {
      pinnedClickKey.current = clickKey;
      setPinnedSources(pins.sources);
      const tab: ReviewTab = pins.clicked.source === 'rmp' ? 'rmp' : 'reddit';
      setReviewTab(tab);
    }

    // Scroll once per citation click, but only after reviews have rendered (loading false).
    // On first mount loading starts true; this effect re-runs when it flips false
    // (it's in the deps) and the scroll fires then.
    if (!loading && scrolledClickKey.current !== clickKey) {
      scrolledClickKey.current = clickKey;
      setTimeout(() => reviewsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 150);
    }
  }, [location.state, location.key, loading]);

  /* ── back to top ── */
  useEffect(() => {
    const handler = () => setShowBackToTop(window.scrollY > 300);
    window.addEventListener('scroll', handler, { passive: true });
    return () => window.removeEventListener('scroll', handler);
  }, []);

  /* ── course filter ── */

  /* An empty selection means every course; picking courses narrows to just those. */
  const unfiltered = selectedCourses.size === 0;
  const selectedLabel = courses.filter(c => selectedCourses.has(c.code)).map(c => c.code).join(', ');

  /* Every stored RMP rating in the selection; the card list below keeps the written ones, deduped. */
  const rmpRatingsInSelection = useMemo(
    () => unfiltered ? reviews : reviews.filter(r => r.courseCode !== null && selectedCourses.has(r.courseCode)),
    [reviews, selectedCourses, unfiltered]);

  /* The reviews behind the tag pill the user clicked, if any. */
  const activeTagIds = useMemo(
    () => activeTag ? new Set(tags.find(t => t.tag === activeTag)?.reviewIds ?? []) : null,
    [activeTag, tags]);

  const filteredRmpReviews = useMemo(
    () => deduplicateByText(
      rmpRatingsInSelection.filter(r => r.comment?.trim() && (!activeTagIds || activeTagIds.has(r.id ?? ''))),
      r => r.comment),
    [rmpRatingsInSelection, activeTagIds]);

  /* Clicking a pill shows the reviews behind it; clicking it again clears the filter. */
  const selectTag = (tag: string) => {
    // older cached data has no review ids; filtering would show an empty list
    if (!tags.find(t => t.tag === tag)?.reviewIds?.length || !reviews.some(r => r.id)) return;
    const next = activeTag === tag ? null : tag;
    setActiveTag(next);
    if (next) {
      setReviewTab('rmp');
      setTimeout(() => reviewsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
    }
  };

  const filteredStudentReviews = useMemo(
    () => filterByCourses(studentReviews, selectedCourses), [studentReviews, selectedCourses]);
  const profSlug = profile?.identity.slug;
  const profileStatus = useProfileStatus();
  usePageViewTracking({
    itemType: 'professor',
    itemKey: loading || loadError ? null : (profSlug ?? null),
    sectionRef: reviewsRef,
    courseFilter: new URLSearchParams(location.search).get('course'),
    enabled: profileStatus === undefined ? undefined : !!profileStatus && profileStatus.exists && !profileStatus.optedOut,
  });
  // Whether the rate popup showed, for the profile popup. It restarts when the slug changes, as RatePopup remounts.
  const [rateGate, setRateGate] = useState<RateGate>(RATE_ENABLED ? 'pending' : 'clear');
  const [profileShown, setProfileShown] = useState(false);
  const [gateSlug, setGateSlug] = useState(profSlug);
  if (gateSlug !== profSlug) {
    setGateSlug(profSlug);
    setProfileShown(false);
    setRateGate(RATE_ENABLED ? 'pending' : 'clear');
  }
  const ratedHere = useMemo(() => {
    const s = loadState();
    return s !== null && profSlug !== undefined && hasRated(s, profSlug);
  }, [profSlug]);

  /* The cards. Unfiltered: the backend's summary. Filtered: the selected courses[] rows
     combined, weighted by rating count, distributions summed. The per-source hover only
     shows unfiltered, since courses[] rows are already blended. */
  const stats = useMemo(() => {
    if (!profile) return null;
    const s = profile.summary;
    if (unfiltered) {
      return {
        rating: s.rating, difficulty: s.difficulty, numRatings: s.numRatings, hoursPerWeek: s.hoursPerWeek,
        breakdown: Object.entries(s.bySource)
          .filter(([, v]) => v.rating !== null)
          .map(([k, v]) => [k, v.rating as number] as [string, number]),
        // RMP plus student ratings: summary.numRatings counts both, so the bars must too.
        distribution: Object.fromEntries(STARS.map(k => [k,
          (profile.sources.rmp.ratingDistribution?.[k] ?? 0) + (profile.sources.survey?.ratingDistribution?.[k] ?? 0)])) as RatingDistribution,
      };
    }
    const rows = courses.filter(c => selectedCourses.has(c.code));
    const weighted = (pick: (c: ProfessorCourse) => number | null) => {
      let sum = 0, n = 0;
      for (const c of rows) {
        const v = pick(c);
        if (v !== null) { sum += v * c.numRatings; n += c.numRatings; }
      }
      return n > 0 ? sum / n : null;
    };
    const distribution = emptyDistribution();
    for (const c of rows) for (const k of STARS) distribution[k] += c.ratingDistribution?.[k] ?? 0;
    return {
      rating: weighted(c => c.rating),
      difficulty: weighted(c => c.difficulty),
      numRatings: rows.reduce((a, c) => a + c.numRatings, 0),
      // Only student ratings report hours, so they weight it, not the RMP-inclusive count.
      hoursPerWeek: (() => {
        let sum = 0, n = 0;
        for (const c of rows) {
          const w = c.numSurveyRatings ?? 0;
          if (c.hoursPerWeek != null && w > 0) { sum += c.hoursPerWeek * w; n += w; }
        }
        return n > 0 ? sum / n : null;
      })(),
      breakdown: [] as [string, number][],
      distribution,
    };
  }, [profile, courses, selectedCourses, unfiltered]);

  const ratingDistribution = useMemo(
    () => STARS.map(k => ({ star: Number(k), count: stats?.distribution[k] ?? 0 })), [stats]);
  const maxCount = useMemo(() => Math.max(...ratingDistribution.map(d => d.count), 1), [ratingDistribution]);

  /* Grades over the same rows as the rating distribution. */
  const gradeDistribution = useMemo(() => {
    let counts: Record<string, number> = {};
    if (unfiltered && profile) {
      counts = { ...profile.sources.rmp.gradeDistribution };
    } else {
      rmpRatingsInSelection.forEach(r => {
        const g = r.grade?.trim();
        if (g && g !== 'N/A' && g !== 'Not sure yet' && g !== 'Rather not say') {
          counts[g] = (counts[g] || 0) + 1;
        }
      });
    }
    // Northeastern has no A+, so fold any into A
    if (counts['A+']) {
      counts['A'] = (counts['A'] || 0) + counts['A+'];
      delete counts['A+'];
    }
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    if (total === 0) return [];
    // Find the range of grades that appear and include all in-between
    const presentIndices = GRADE_ORDER.map((g, i) => counts[g] ? i : -1).filter(i => i >= 0);
    if (presentIndices.length === 0) return [];
    const minIdx = Math.min(...presentIndices);
    const maxIdx = Math.max(...presentIndices);
    return GRADE_ORDER.slice(minIdx, maxIdx + 1).map(g => ({
      grade: g,
      count: counts[g] || 0,
      pct: ((counts[g] || 0) / total) * 100,
      color: GRADE_COLORS[g] || '#999'
    }));
  }, [profile, rmpRatingsInSelection, unfiltered]);

  useEffect(() => {
    const el = gradesRef.current;
    if (!el) return;
    const obs = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) {
        setGradesAnimated(true);
        obs.disconnect();
      }
    }, { threshold: 0.3 });
    obs.observe(el);
    return () => obs.disconnect();
  }, [profile, gradeDistribution.length]);

  const pinSnippets = useMemo(() => ({
    rmp: pinnedSources.filter((p) => p.source === 'rmp').map((p) => p.snippet),
    // sources with null/unknown source came from Reddit historically (see SOURCE_LABEL default)
    reddit: pinnedSources.filter((p) => p.source === 'reddit' || p.source == null).map((p) => p.snippet),
  }), [pinnedSources]);

  const sortedReviews = useMemo(() => {
    const sorted = [...filteredRmpReviews].sort((a, b) => {
      if (sortBy === 'oldest') return new Date(a.date).getTime() - new Date(b.date).getTime();
      if (sortBy === 'highest') return b.quality - a.quality;
      if (sortBy === 'lowest') return a.quality - b.quality;
      return new Date(b.date).getTime() - new Date(a.date).getTime();
    });
    return pinnedFirst(sorted, (r) => r.comment || '', pinSnippets.rmp);
  }, [filteredRmpReviews, sortBy, pinSnippets.rmp]);

  const redditQuery = redditSearch.trim().toLowerCase();
  const filteredRedditMentions = useMemo(() => {
    const filtered = redditMentions.filter(m =>
      (redditSentiment === 'all' || m.sentiment === redditSentiment) &&
      (redditQuery === '' || m.body.toLowerCase().includes(redditQuery))
    );
    return pinnedFirst(filtered, (m) => m.body || '', pinSnippets.reddit);
  }, [redditMentions, redditSentiment, redditQuery, pinSnippets.reddit]);

  const formatRedditDate = (utc: string | null): string => {
    if (!utc) return '';
    const d = new Date(utc);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
  };

  const sentimentBorderColor = (s: RedditMention['sentiment']): string =>
    s === 'positive' ? '#27ae60' : s === 'negative' ? '#e74c3c' : s === 'neutral' ? '#f39c12' : '#95a5a6';

  // Reddit permalinks are site-relative (e.g. "/r/NEU/comments/..."); allow those and
  // absolute http(s) URLs only, blocking javascript:/data: and other schemes.
  const safeRedditUrl = (url: string | null): string | null => {
    if (!url) return null;
    if (url.startsWith('/')) return `https://www.reddit.com${url}`;
    return safeHttpUrl(url) ?? null;
  };

  const ratedCourses = useMemo(() => courses.filter(c => c.numRatings > 0), [courses]);
  const courseOptions = useMemo(
    () => [{ value: 'all', label: 'All courses' }, ...ratedCourses.map(c => ({ value: c.code, label: c.code }))],
    [ratedCourses]);

  /* Filtering can drop the chart row above the courses, so the clicked row is put back where it was on screen.
     Safari has no native scroll anchoring, and Chrome's misses when its anchor was inside the dropped row. */
  const courseAnchor = useRef<{ el: HTMLElement; top: number } | null>(null);
  useLayoutEffect(() => {
    const a = courseAnchor.current;
    courseAnchor.current = null;
    if (a) window.scrollBy(0, a.el.getBoundingClientRect().top - a.top);
  }, [selectedCourses]);

  const toggleCourse = (code: string, row: HTMLElement) => {
    courseAnchor.current = { el: row, top: row.getBoundingClientRect().top };
    setSelectedCourses(prev => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      /* Picking every rated course is the same as no filter when no review lacks a course code:
         snap back to it so the stats match "All courses" and the next click filters instead
         of removing. Uncoded reviews make it a real filter, so it stays. Banner-only rows
         (taught, never rated) add nothing, so they don't count. */
      const coversAll = ratedCourses.length > 0 && ratedCourses.every(c => next.has(c.code))
        && reviews.every(r => r.courseCode !== null && next.has(r.courseCode));
      return coversAll ? new Set() : next;
    });
  };

  useEffect(() => { setVisibleReviews(10); }, [sortBy, reviewTab]);
  useEffect(() => { setVisibleStudentReviews(10); }, [reviewTab, selectedCourses]);
  // Reset visible reviews when course filter changes, but only if the filtered list got smaller
  useEffect(() => { setVisibleReviews(v => Math.min(v, Math.max(10, filteredRmpReviews.length))); }, [selectedCourses.size, filteredRmpReviews.length]);

  useDialog(isImageModalOpen, () => setIsImageModalOpen(false), imageModalRef, imageCloseRef);

  if (loading) return (
    <div className="prof-page">
      <div className="prof-loading">
        <div className="prof-loading-spinner" />
        <p>Loading professor data…</p>
      </div>
    </div>
  );

  if (loadError === 'not_found') return <NotFound kind="professor" />;
  if (loadError || !profile || !stats) return <div className="prof-page"><LoadError /></div>;

  const identity = profile.identity;
  // Ratings, not reviews: reviews[] holds approved comments only. There is no survey-only count per
  // course (courses[].numRatings mixes in RMP), so a course filter gets the link, not a counted card.
  const surveyCount = profile.sources.survey.numRatings;
  // Signed out, the API holds RateMyHusky comments back and sends only how many there are.
  const lockedReviews = profile.sources.survey.lockedReviews ?? 0;
  // The tab counts the course filter's share of them, as the RMP tab does; the sign-in card keeps
  // the total, since signing in shows them all. No lockedCourses (a page cached before it): the total.
  const lockedCourses = profile.sources.survey.lockedCourses;
  const lockedInFilter = lockedCourses
    ? filterByCourses(lockedCourses.map(course => ({ course })), selectedCourses).length : lockedReviews;
  const openRmhSignIn = () => window.dispatchEvent(new CustomEvent('open-signin', {
    detail: { reason: 'Sign in to read RateMyHusky comments from other Huskies.' },
  }));
  const profLast = lastName(identity.name);
  const rateCourse = selectedCourses.size === 1 ? [...selectedCourses][0] : null;
  // Signed out with comments held back, the sign-in card stands alone: two stacked cards read as clutter.
  const showRateCard = RATE_ENABLED && !ratedHere && unfiltered && surveyCount < 5 && !locked;
  const showRateLink = RATE_ENABLED && !ratedHere && !showRateCard;
  const summary = profile.summary;
  const rmp = profile.sources.rmp;
  // A selection of courses no one has rated has nothing to chart either.
  const noRatings = stats.numRatings === 0;
  const scrollToCharts = () => chartsRef.current?.scrollIntoView({ behavior: 'smooth' });
  const rmpUrl = safeHttpUrl(rmp.professorUrl);
  // `?? []`: a payload cached before awards shipped has no key.
  const awards = profile.awards ?? [];

  /* Mirrors render.professor_html's two forms character for character (the crawler copy
     and the page must agree). Two decimals: toFixed(2) reproduces Python's .2f. */
  const seoDescription = rmp.available && rmp.rating !== null
    ? `${identity.name} professor reviews and ratings: ${rmp.rating.toFixed(2)}/5 from ${rmp.numRatings} RMP ratings at Northeastern` +
      (rmp.wouldTakeAgainPct != null ? ` (${rmp.wouldTakeAgainPct}% would take again)` : '') +
      `. RateMyProfessor + Reddit.`
    : `${identity.name}, Northeastern${identity.department ? ` ${identity.department}` : ''} professor: no Rate My Professors ratings yet. RateMyProfessor + Reddit.`;

  const profCanonical = `https://ratemyhusky.com/professors/${identity.slug}`;
  const profJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ProfilePage',
    dateModified: new Date().toISOString().slice(0, 10),
    mainEntity: {
      '@type': 'Person',
      name: identity.name,
      jobTitle: 'Professor',
      worksFor: {
        '@type': 'CollegeOrUniversity',
        name: 'Northeastern University',
        sameAs: 'https://www.northeastern.edu',
      },
      ...(identity.department ? { knowsAbout: identity.department } : {}),
      url: profCanonical,
      ...(identity.imageUrl ? { image: identity.imageUrl } : {}),
      ...(rmpUrl ? { sameAs: [rmpUrl] } : {}),
      ...(awards.length ? { award: awards.map(a => `${a.award}, ${a.awardingBody} (${a.yearLabel})`) } : {}),
      // schema.org Person does not support aggregateRating (Google rejects it
      // as an invalid object type in Rich Results), so it is intentionally omitted.
    },
  };
  const profBreadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: 'https://ratemyhusky.com/' },
      { '@type': 'ListItem', position: 2, name: 'Professors', item: 'https://ratemyhusky.com/professors' },
      { '@type': 'ListItem', position: 3, name: identity.name, item: profCanonical },
    ],
  };

  const renderCourseRow = (c: ProfessorCourse) => {
    const code = c.code;
    const terms = [...new Set((c.terms ?? []).map(cleanTerm))].filter(t => /\b20\d{2}\b/.test(t)).sort((a, b) => termSortKey(b) - termSortKey(a));
    const termsExpanded = expandedTerms.has(code);
    const hiddenTermCount = terms.length - MAX_VISIBLE_TERMS;
    const unrated = c.numRatings === 0;
    const hasPage = c.hasPage ?? c.name != null;
    return (
    <div
      key={c.code}
      className={`prof-course-row ${!canFilter || unrated ? 'prof-course-row-static' : selectedCourses.has(c.code) ? 'selected' : ''}`}
      onClick={canFilter && !unrated ? (e) => toggleCourse(c.code, e.currentTarget) : undefined}
    >
      <div className="prof-course-row-main">
        <span className="prof-course-code">{c.code}</span>
        <span className="prof-course-title">{c.name ?? ''}</span>
        {unrated && <span className="prof-course-terms">No ratings yet</span>}
      </div>
      {(hasPage || terms.length > 0) && (
        <div className="prof-course-lower">
          {terms.length > 0 && (
            <div className="prof-course-term-tags">
              {terms.slice(0, MAX_VISIBLE_TERMS).map(t => <span key={t} className="prof-course-term-tag">{t}</span>)}
              {hiddenTermCount > 0 && !termsExpanded && !closingTerms.has(code) && (
                <span
                  className="prof-course-term-tag prof-course-term-more"
                  onClick={(e) => { e.stopPropagation(); setExpandedTerms(prev => { const next = new Set(prev); next.add(code); return next; }); }}
                >
                  +{hiddenTermCount} more
                </span>
              )}
              {terms.slice(MAX_VISIBLE_TERMS).map((t, i) => {
                const isClosing = closingTerms.has(code);
                const reverseI = hiddenTermCount - 1 - i;
                return <span key={t} className={`prof-course-term-tag prof-course-term-hidden ${termsExpanded || isClosing ? 'visible' : ''} ${isClosing ? 'closing' : ''}`} style={isClosing ? { animationDelay: `${reverseI * 0.04}s` } : termsExpanded ? { animationDelay: `${i * 0.04}s` } : undefined}>{t}</span>;
              })}
              {hiddenTermCount > 0 && (termsExpanded || closingTerms.has(code)) && (
                <span
                  className={`prof-course-term-tag prof-course-term-more ${closingTerms.has(code) ? 'closing' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    if (closingTerms.has(code)) return;
                    setClosingTerms(prev => { const next = new Set(prev); next.add(code); return next; });
                    setTimeout(() => {
                      setExpandedTerms(prev => { const next = new Set(prev); next.delete(code); return next; });
                      setClosingTerms(prev => { const next = new Set(prev); next.delete(code); return next; });
                    }, hiddenTermCount * 40 + 200);
                  }}
                >
                  <TermCollapseChevron />
                </span>
              )}
            </div>
          )}
          {hasPage && (
          <div className="prof-course-view">
            <Link
              to={`/courses/${c.code.toLowerCase()}`}
              state={{ fromPage: { label: identity.name, url: `/professors/${slug}` } }}
              className="prof-course-view-btn"
              onClick={(e) => e.stopPropagation()}
            >
              View Course
            </Link>
          </div>
          )}
        </div>
      )}
    </div>
    );
  };

  return (
    <div className="prof-page">
      <Seo
        title={`${identity.name} Reviews & Ratings | Northeastern${identity.department ? ` ${identity.department}` : ''}`}
        description={seoDescription}
        canonical={profCanonical}
        image={identity.imageUrl}
        ogType="profile"
        jsonLd={[profJsonLd, profBreadcrumbJsonLd]}
      />
      <header className="prof-hero">
        <div className="prof-hero-bg" style={{ backgroundImage: `url(${neuIcon})` }} />
        <div className="prof-hero-glow" />
        <Breadcrumbs items={[
          { label: 'Professors', to: '/professors' },
          { label: identity.name },
        ]} />
        <div className="prof-hero-inner">
          <div
            className={`prof-avatar ${identity.imageUrl ? 'prof-avatar-clickable' : ''}`}
            onClick={() => {
              if (identity.imageUrl) setIsImageModalOpen(true);
            }}
            role={identity.imageUrl ? 'button' : undefined}
            tabIndex={identity.imageUrl ? 0 : undefined}
            onKeyDown={(e) => {
              if (!identity.imageUrl) return;
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                setIsImageModalOpen(true);
              }
            }}
            aria-label={identity.imageUrl ? `Open larger photo of ${identity.name}` : undefined}
          >
            {identity.imageUrl ? (
              <img
                // Keyed per photo so both remount on a new one, resetting onError's display:none;
                // prefixed so the two siblings' keys differ.
                key={`img:${identity.imageUrl}`}
                src={photoThumb(identity.imageUrl)}
                alt={identity.name}
                className="prof-avatar-img"
                style={{ objectPosition: `${identity.focusX ?? 50}% ${identity.focusY ?? 30}%` }}
                onError={thumbOnError(identity.imageUrl, (target) => {
                  target.style.display = 'none';
                  const initials = target.parentElement?.querySelector('.prof-avatar-initials') as HTMLElement;
                  if (initials) initials.style.display = 'flex';
                })}
              />
            ) : null}
            <span
              key={`initials:${identity.imageUrl ?? ''}`}
              className="prof-avatar-initials"
              style={identity.imageUrl ? { display: 'none' } : undefined}
            >
              {identity.name.split(' ').map(n => n[0]).join('')}
            </span>
          </div>
          <div className="prof-hero-info">
            <h1 className="prof-name">
              {identity.name}
              <BookmarkButton itemType="professor" itemKey={identity.slug} size="md" className="prof-hero-bookmark" label={identity.name} />
            </h1>
            {/* Without a hub page the department opens the catalog filtered to it, which lists
                rated professors only: so only from a rated professor, who is sure to be on it. */}
            {identity.department && (
              <p className="prof-dept">
                {identity.departmentSlug || summary.rating !== null ? (
                  <Link
                    className="prof-dept-link"
                    to={identity.departmentSlug
                      ? `/departments/${identity.departmentSlug}`
                      : `/professors?dept=${encodeURIComponent(identity.department)}`}
                  >
                    {identity.department}
                  </Link>
                ) : identity.department}
              </p>
            )}
            {awards.length > 0 && (
              <ul className="prof-awards" aria-label="Teaching awards">
                {groupAwards(awards).map(({ label, award: a, years }) => (
                  <li key={a.award}>
                    <a
                      className="prof-award"
                      href={safeHttpUrl(a.sourceUrl)}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={`${a.award}, ${a.awardingBody}, ${years.join(', ')}. Opens the latest announcement.`}
                    >
                      <svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="6" /><path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11" /></svg>
                      <span>{label}</span>
                      <span className="prof-award-year">{years.join(', ')}</span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
            {tags.length > 0 && (
              <ul className="prof-tags" aria-label="What students mention">
                {tags.map(({ tag, count }) => (
                  <li key={tag}>
                    <button
                      type="button"
                      className={`prof-tag${activeTag === tag ? ' active' : ''}`}
                      title={`Mentioned in ${count} reviews. Click to see them.`}
                      aria-pressed={activeTag === tag}
                      onClick={() => selectTag(tag)}
                    >
                      {tagLabel(tag)}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </header>

      <section className="prof-stats">
        <div className={`prof-stat-card${stats.breakdown.length > 1 ? ' prof-stat-clickable' : ''}`}>
          <span className="prof-stat-value">{stats.rating !== null ? <AnimatedNumber value={stats.rating} /> : '—'}</span>
          {/* The icon hangs off the text's right edge, so the text stays centered and the icon
              stays beside it when a wrapping label in another card makes this row taller. */}
          <span className="prof-stat-label">
            <span style={{ position: 'relative' }}>
              Overall Rating
              {stats.breakdown.length > 1 && (
                <svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ position: 'absolute', left: '100%', top: '50%', transform: 'translateY(-50%)', marginLeft: '4px', opacity: 0.6 }}><circle cx="12" cy="12" r="10"></circle><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"></path><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>
              )}
            </span>
          </span>
          <div className="prof-stat-extra">
            {noRatings ? <span className="prof-stat-hint">No ratings yet</span> : <StarRating rating={stats.rating ?? 0} size="lg" />}
          </div>
          {/* One source's score is the overall score, so the breakdown only shows for two or more. */}
          {stats.breakdown.length > 1 && (
            <div className="prof-stat-breakdown">
              {stats.breakdown.map(([source, rating]) => (
                <span key={source}>{SOURCE_LABELS[source] ?? source.toUpperCase()}: {rating.toFixed(2)}</span>
              ))}
            </div>
          )}
        </div>
        <div className="prof-stat-card">
          <span className="prof-stat-value">{stats.difficulty !== null ? <AnimatedNumber value={stats.difficulty} /> : '—'}</span>
          <span className="prof-stat-label">Difficulty</span>
          <div className="prof-stat-extra">
            <div className="prof-difficulty-bar">
              <div className="prof-difficulty-fill" style={{
                width: `${((stats.difficulty ?? 0) / 5) * 100}%`,
                background: difficultyColor(stats.difficulty ?? 0),
              }} />
            </div>
          </div>
        </div>
        <div className="prof-stat-card">
          <span className={`prof-stat-value ${summary.wouldTakeAgainPct !== null ? 'green' : ''}`}>
            {summary.wouldTakeAgainPct !== null ? <AnimatedNumber value={summary.wouldTakeAgainPct} decimals={0} suffix="%" /> : '—'}
          </span>
          <span className="prof-stat-label">Would Take Again</span>
          {/* The percentage isn't split by course, so a course filter swaps the bar for that note. */}
          <div className="prof-stat-extra">
            {unfiltered ? (
              <div className="prof-difficulty-bar">
                <div className="prof-difficulty-fill" style={{ width: `${summary.wouldTakeAgainPct ?? 0}%`, background: '#27ae60' }} />
              </div>
            ) : <span className="prof-stat-hint">All courses</span>}
          </div>
        </div>
        <div className="prof-stat-card">
          <span className="prof-stat-value">
            {stats.hoursPerWeek !== null ? <AnimatedNumber value={stats.hoursPerWeek} decimals={1} suffix="h" /> : '—'}
          </span>
          <span className="prof-stat-label">Avg Hrs / Week</span>
        </div>
        <div
          className={`prof-stat-card${noRatings ? '' : ' prof-stat-clickable'}`}
          role={noRatings ? undefined : 'button'}
          tabIndex={noRatings ? undefined : 0}
          onClick={noRatings ? undefined : scrollToCharts}
          onKeyDown={noRatings ? undefined : e => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); scrollToCharts(); }
          }}
        >
          <span className="prof-stat-value">{stats.numRatings.toLocaleString()}</span>
          <span className="prof-stat-label">Total Ratings</span>
          <div className="prof-stat-extra">{!noRatings && <span className="prof-stat-hint">View distribution ↓</span>}</div>
        </div>
        <div className="prof-stat-card">
          {profile.lastTaught
            ? <span className="prof-stat-value prof-stat-value-text"><FitText>{seasonYear(profile.lastTaught)}</FitText></span>
            : <span className="prof-stat-value">—</span>}
          <span className="prof-stat-label">Last Taught</span>
          <div className="prof-stat-extra">{profile.lastTaught && <span className="prof-stat-hint">{relativeTerm(profile.lastTaught)}</span>}</div>
        </div>
        {/* A 7th card would sit alone on a row at every width: give it a layout before turning this on. */}
        {SHOW_SURVEY_STATS && (
          <div className="prof-stat-card prof-stat-clickable" onClick={() => reviewsRef.current?.scrollIntoView({ behavior: 'smooth' })}>
            <span className="prof-stat-value">{summary.numComments.toLocaleString()}</span>
            <span className="prof-stat-label">Reviews &amp; Mentions</span>
            <div className="prof-stat-extra"><span className="prof-stat-hint">Read reviews ↓</span></div>
          </div>
        )}
      </section>

      <div className="prof-hero-actions-row">
        {RATE_ENABLED && (
        <Link to={rateHref(identity.slug, 'hero')} className="prof-rate-btn" ref={heroRateRef}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 20h9" /><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
          </svg>
          Rate this professor
        </Link>
        )}
        <Link
          to={`/compare?a=${encodeURIComponent(identity.slug)}`}
          className={RATE_ENABLED ? 'prof-compare-btn prof-compare-btn--outline' : 'prof-compare-btn'}
        >
          Compare
        </Link>
        {rmpUrl && (
          <a href={rmpUrl} target="_blank" rel="noreferrer" className="prof-rmp-btn">
            View on RMP →
          </a>
        )}
      </div>

      {(!noRatings || gradeDistribution.length > 0) && (
      <section className="prof-section prof-charts-row" ref={chartsRef}>
        {!noRatings && (
        <div className="prof-chart-card">
          <h3 className="prof-chart-title">Rating Distribution</h3>
          <div className="prof-distribution">
            {ratingDistribution.map((d) => (
              <RatingBar key={d.star} star={d.star} count={d.count} max={maxCount} />
            ))}
          </div>
        </div>
        )}
        {gradeDistribution.length > 0 && (
          <div className="prof-chart-card" ref={gradesRef}>
            <h3 className="prof-chart-title">Grade Distribution</h3>
                  <div className="prof-grades">
                    {gradeDistribution.map((g) => (
                      <div key={g.grade} className="prof-grade-row">
                        <span className="prof-grade-label" style={{ color: g.color }}>{g.grade}</span>
                        <div className="prof-grade-track">
                          <div className="prof-grade-fill" style={{ width: gradesAnimated ? `${g.pct}%` : '0%', background: g.color }} />
                        </div>
                        <span className="prof-grade-count">{g.count}</span>
                      </div>
                    ))}
                  </div>
          </div>
        )}
      </section>
      )}

      {isImageModalOpen && identity.imageUrl && (
        <div className="prof-image-modal-overlay" onClick={() => setIsImageModalOpen(false)}>
          <div
            ref={imageModalRef}
            role="dialog"
            aria-modal="true"
            aria-label={`Photo of ${identity.name}`}
            className="prof-image-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              ref={imageCloseRef}
              type="button"
              className="prof-image-modal-close"
              onClick={() => setIsImageModalOpen(false)}
              aria-label="Close enlarged professor image"
            >
              ×
            </button>
            {/* Our saved copy shows until the original loads, and stays if it never does
                (universities delete old photos). */}
            <img
              src={loadedPhoto === identity.imageUrl ? identity.imageUrl : photoThumb(identity.imageUrl)}
              alt={identity.name}
              className="prof-image-modal-img"
              onError={thumbOnError(identity.imageUrl, () => setIsImageModalOpen(false))}
              onLoad={(e) => {
                // Limit how far small photos stretch. 2.25x takes a 320px saved copy to the
                // popup's full 720px, so it doesn't resize when the original replaces it.
                const img = e.currentTarget;
                img.parentElement!.style.maxWidth = `${img.naturalWidth * 2.25}px`;
              }}
            />
            <img src={identity.imageUrl} alt="" hidden onLoad={() => setLoadedPhoto(identity.imageUrl)} />
          </div>
        </div>
      )}

      {courses.length > 0 && (
        <section className="prof-section">
          <div className="prof-section-header">
            <h2 className="prof-section-title">Courses Taught</h2>
            <div className="prof-section-actions">
              {unfiltered
                ? (canFilter && ratedCourses.length > 1 && <span className="prof-section-hint">Click a course to filter reviews</span>)
                : <button className="prof-action-link" onClick={() => setSelectedCourses(new Set())}>Show all courses</button>}
            </div>
          </div>
          <div className="prof-courses-compact">
            {courses.slice(0, COURSES_COLLAPSED_LIMIT).map(renderCourseRow)}
            {courses.length > COURSES_COLLAPSED_LIMIT && (
              <>
                <div className={`prof-courses-extra ${showAllCourses ? 'open' : ''}`}>
                  <div>{courses.slice(COURSES_COLLAPSED_LIMIT).map(renderCourseRow)}</div>
                </div>
                <button className="prof-courses-toggle" onClick={() => setShowAllCourses(v => !v)}>
                  {showAllCourses ? 'Show fewer' : `+${courses.length - COURSES_COLLAPSED_LIMIT} more courses`}
                  <svg className={`prof-courses-toggle-icon ${showAllCourses ? 'expanded' : ''}`} width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="6 9 12 15 18 9" />
                  </svg>
                </button>
              </>
            )}
          </div>
        </section>
      )}


      <section className="prof-section prof-reviews-section" ref={reviewsRef}>
        <div className="prof-reviews-header">
          <h2 className="prof-section-title">What Students Say</h2>
          <div className="prof-review-tabs" ref={reviewTabsRef}>
            <div 
              className={`prof-review-pill-background ${isReviewPillReady ? 'animate' : ''}`} 
              style={{ 
                transform: `translateX(${reviewPillStyle.left}px)`, 
                width: `${reviewPillStyle.width}px`, 
                opacity: reviewPillStyle.opacity, 
                visibility: reviewPillStyle.opacity === 0 ? 'hidden' : 'visible' 
              }} 
            />
            {RATE_ENABLED && (
              <button className={`prof-review-tab ${reviewTab === 'students' ? 'active' : ''}`} onClick={() => { setReviewTab('students'); if (locked) openRmhSignIn(); }}>
                <span className="prof-review-tab-full">RateMyHusky ({locked ? lockedInFilter : filteredStudentReviews.length})</span>
                <span className="prof-review-tab-short">RateMyHusky ({locked ? lockedInFilter : filteredStudentReviews.length})</span>
              </button>
            )}
            <button className={`prof-review-tab ${reviewTab === 'rmp' ? 'active' : ''}`} onClick={() => setReviewTab('rmp')}>
              <span className="prof-review-tab-full">RMP reviews ({filteredRmpReviews.length})</span>
              <span className="prof-review-tab-short">RMP ({filteredRmpReviews.length})</span>
            </button>
            <button className={`prof-review-tab ${reviewTab === 'reddit' ? 'active' : ''}`} onClick={() => setReviewTab('reddit')}>
              <span className="prof-review-tab-full">Reddit mentions ({redditMentions.length})</span>
              <span className="prof-review-tab-short">Reddit ({redditMentions.length})</span>
            </button>
          </div>
        </div>

        {reviewTab === 'students' && (
          <>
            {((canFilter && ratedCourses.length > 1 && !locked) || showRateLink) && (
              <div className="prof-reviews-filters">
                {canFilter && ratedCourses.length > 1 && !locked && (
                  <Dropdown
                    ariaLabel="Filter reviews by course"
                    className="feedback-dropdown"
                    options={courseOptions}
                    value={unfiltered ? 'all' : selectedCourses.size === 1 ? [...selectedCourses][0] : ''}
                    onChange={v => setSelectedCourses(v === 'all' ? new Set() : new Set([v]))}
                    placeholder={`${selectedCourses.size} courses`}
                  />
                )}
                {showRateLink && (
                  <Link to={rateHref(identity.slug, 'tab_link', rateCourse)} className="prof-action-link prof-rate-link">Rate this professor</Link>
                )}
              </div>
            )}
            {!unfiltered && !locked && (
              <div className="prof-active-filter">
                Showing {filteredStudentReviews.length} review{filteredStudentReviews.length === 1 ? '' : 's'} for <strong>{selectedLabel}</strong>
                <button className="prof-action-link" onClick={() => setSelectedCourses(new Set())}>Show all</button>
              </div>
            )}
            {showRateCard && (
              <div className="prof-rate-card" ref={rateCardRef}>
                <p className="prof-rate-card-text">
                  {surveyCount === 0
                    ? `Be the first Husky to rate Prof. ${profLast}`
                    : `Only ${surveyCount} ${surveyCount === 1 ? 'Husky has' : 'Huskies have'} rated Prof. ${profLast}. Help a Husky out.`}
                </p>
                <Link to={rateHref(identity.slug, surveyCount === 0 ? 'tab_empty' : 'tab_few')} className="prof-rate-btn">Rate this professor</Link>
              </div>
            )}
            {locked && (
              <div className="prof-rate-card">
                <p className="prof-rate-card-text">
                  Sign in to read {lockedReviews} RateMyHusky {lockedReviews === 1 ? 'comment' : 'comments'}.
                </p>
                <button className="prof-rate-btn" onClick={openRmhSignIn}>Sign In</button>
              </div>
            )}
            {!locked && <div className="prof-reviews-list">
              {filteredStudentReviews.length === 0 ? (
                !(showRateCard && surveyCount === 0) && (
                <p className="prof-no-reviews">
                  {studentReviews.length === 0 ? 'No RateMyHusky reviews yet.' : 'No reviews match current filters.'}
                </p>
                )
              ) : (
                filteredStudentReviews.slice(0, visibleStudentReviews).map(r => (
                  <div key={r.id} id={`review-${r.id}`} className="prof-review-card" style={{ borderLeftColor: r.rating >= 4 ? '#27ae60' : r.rating >= 3 ? '#f39c12' : '#e74c3c' }}>
                    <div className="prof-review-top">
                      <div className="prof-review-ratings">
                        <div className="prof-review-rating-item">
                          <span className="prof-review-rating-label">Quality</span>
                          <span className="prof-review-rating-value" data-score={String(r.rating)}>{r.rating}</span>
                        </div>
                      </div>
                      <div className="prof-review-meta">
                        {r.course && <span className="prof-review-course">{courseCode(r.course)}</span>}
                        {r.when && <span className="prof-review-date">{r.when}</span>}
                      </div>
                    </div>
                    <p className="prof-review-comment">{r.comment}</p>
                    <div className="prof-review-bottom">
                      <div className="prof-review-pills">
                        <button
                          className="prof-action-link prof-review-report"
                          onClick={() => window.dispatchEvent(new CustomEvent('open-feedback', {
                            detail: { type: 'reviewreport', description: reportDescription(identity.slug, r.id) },
                          }))}
                        >
                          Report
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>}
            {visibleStudentReviews < filteredStudentReviews.length && (
              <button className="prof-load-more" onClick={() => setVisibleStudentReviews(v => v + 10)}>
                Load More
              </button>
            )}
          </>
        )}

        {reviewTab === 'rmp' && (
          <>
            <div className="prof-reviews-filters">
              {canFilter && ratedCourses.length > 1 && (
                <Dropdown
                  ariaLabel="Filter reviews by course"
                  className="feedback-dropdown"
                  options={courseOptions}
                  value={unfiltered ? 'all' : selectedCourses.size === 1 ? [...selectedCourses][0] : ''}
                  onChange={v => setSelectedCourses(v === 'all' ? new Set() : new Set([v]))}
                  placeholder={`${selectedCourses.size} courses`}
                />
              )}
              <Dropdown ariaLabel="Sort reviews" className="feedback-dropdown" options={sortOptions} value={sortBy} onChange={setSortBy} placeholder="Sort by…" />
            </div>
            {(!unfiltered || activeTag) && (
              <div className="prof-active-filter">
                Showing {filteredRmpReviews.length} review{filteredRmpReviews.length === 1 ? '' : 's'}
                {activeTag && <> mentioning <strong>{tagLabel(activeTag)}</strong></>}
                {!unfiltered && <> for <strong>{selectedLabel}</strong></>}
                <button className="prof-action-link" onClick={() => { setSelectedCourses(new Set()); setActiveTag(null); }}>Show all</button>
              </div>
            )}
            <div className="prof-reviews-list">
              {sortedReviews.length === 0 ? (
                <p className="prof-no-reviews">{reviews.length === 0 ? 'No reviews yet.' : unfiltered ? 'No reviews match current filters.' : `No written reviews for ${selectedLabel} yet.`}</p>
              ) : (
                sortedReviews.slice(0, visibleReviews).map((r, i) => (
                  <div key={i} className={`prof-review-card ${isPinned(r.comment || '', pinSnippets.rmp) ? 'is-ask-pinned' : ''}`} style={{ borderLeftColor: r.quality >= 4 ? '#27ae60' : r.quality >= 3 ? '#f39c12' : '#e74c3c' }}>
                    {isPinned(r.comment || '', pinSnippets.rmp) && <span className="ask-pinned-label">From your question</span>}
                    <div className="prof-review-top">
                      <div className="prof-review-ratings">
                        <div className="prof-review-rating-item">
                          <span className="prof-review-rating-label">Quality</span>
                          <span className="prof-review-rating-value" data-score={String(r.quality)}>{r.quality}</span>
                        </div>
                        <div className="prof-review-rating-item">
                          <span className="prof-review-rating-label">Difficulty</span>
                          <span className="prof-review-rating-value" data-score={String(6 - r.difficulty)}>{r.difficulty}</span>
                        </div>
                      </div>
                      <div className="prof-review-meta">
                        <span className="prof-review-course">{courseCode(r.course)}</span>
                        <span className="prof-review-date">{formatReviewDate(r.date)}</span>
                      </div>
                    </div>
                    {r.comment && <p className="prof-review-comment">{r.comment}</p>}
                    <div className="prof-review-bottom">
                      {r.tags && (
                        <div className="prof-review-tags">
                          {r.tags.split('--').map(t => t.trim()).filter(Boolean).map((t, ti) => (
                            <span key={ti} className="prof-review-tag">{t}</span>
                          ))}
                        </div>
                      )}
                      <div className="prof-review-pills">
                        {r.grade && r.grade !== 'N/A' && <span className="prof-review-pill">Grade: {r.grade === 'A+' ? 'A' : r.grade}</span>}
                        {r.attendance && r.attendance !== 'N/A' && <span className="prof-review-pill">Attendance: {r.attendance === 'true' || r.attendance === 'Mandatory' ? 'Mandatory' : 'Not Mandatory'}</span>}
                        {r.textbook && r.textbook !== 'N/A' && <span className="prof-review-pill">Textbook: {r.textbook === 'true' || r.textbook === 'Yes' ? 'Yes' : 'No'}</span>}
                        {r.online_class && r.online_class !== 'N/A' && <span className="prof-review-pill">{r.online_class === 'true' || r.online_class === 'Yes' ? 'Online' : 'In-Person'}</span>}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
            {visibleReviews < sortedReviews.length && (
              <button className="prof-load-more" onClick={() => setVisibleReviews(v => v + 10)}>
                Load More
              </button>
            )}
          </>
        )}

        {reviewTab === 'reddit' && (
          <>
            <div className="prof-reddit-controls">
              <div className="reddit-search-container">
                <input
                  type="text"
                  className="reddit-search-input"
                  aria-label="Search Reddit mentions"
                  placeholder="Search Reddit mentions..."
                  value={redditSearch}
                  onChange={e => { setRedditSearch(e.target.value); setVisibleRedditMentions(10); }}
                />
              </div>
              <Dropdown ariaLabel="Filter mentions by sentiment" className="reddit-sort-dropdown" options={redditSentimentOptions} value={redditSentiment} onChange={(v) => { setRedditSentiment(v); setVisibleRedditMentions(10); }} />
            </div>
            <div className="prof-reddit-list">
              {filteredRedditMentions.length === 0 ? (
                redditMentions.length === 0 ? (
                  <p className="prof-no-reviews">No Reddit mentions found for this professor.</p>
                ) : (
                  // The search or sentiment filter hid every mention: say so, and offer the way back.
                  <p className="prof-no-reviews">
                    No mentions match these filters.{' '}
                    <button
                      className="prof-action-link"
                      onClick={() => { setRedditSearch(''); setRedditSentiment('all'); setVisibleRedditMentions(10); }}
                    >
                      Clear filters
                    </button>
                  </p>
                )
              ) : (
                filteredRedditMentions.slice(0, visibleRedditMentions).map((m, i) => {
                  const redditUrl = safeRedditUrl(m.permalink);
                  const dateStr = formatRedditDate(m.created_utc);
                  const sScore = m.sentiment_score ?? 0;
                  // Clamp the pointer so the label/arrow never clip the card edge at extreme scores.
                  const markerPct = Math.min(90, Math.max(10, (sScore + 1) / 2 * 100));
                  const magnitudePct = Math.round(Math.abs(sScore) * 100);
                  const word = m.sentiment ? m.sentiment.charAt(0).toUpperCase() + m.sentiment.slice(1) : 'Neutral';
                  const label = `${word} (${magnitudePct}%)`;
                  return (
                  <div key={i} className={`reddit-comment-bubble ${isPinned(m.body || '', pinSnippets.reddit) ? 'is-ask-pinned' : ''}`}>
                    {isPinned(m.body || '', pinSnippets.reddit) && <span className="ask-pinned-label">From your question</span>}
                    <div className="reddit-comment-meta">
                      {dateStr && <span className="reddit-comment-date">{dateStr}</span>}
                      <div className="reddit-comment-actions">
                        {m.score != null && <span className="reddit-comment-score">▲ {m.score}</span>}
                        {redditUrl && <a className="reddit-comment-link" href={redditUrl} target="_blank" rel="noopener noreferrer">View on Reddit ↗</a>}
                      </div>
                    </div>
                    <p className="reddit-comment-body">{m.body}</p>
                    <div className="reddit-sentiment">
                      <div className="reddit-sentiment-pointer" style={{ left: `${markerPct}%` }}>
                        <span className="reddit-sentiment-label" style={{ color: sentimentBorderColor(m.sentiment) }}>{label}</span>
                        <span className="reddit-sentiment-arrow" style={{ color: sentimentBorderColor(m.sentiment) }}>▼</span>
                      </div>
                      <div className="reddit-sentiment-track" />
                    </div>
                  </div>
                  );
                })
              )}
            </div>
            {visibleRedditMentions < filteredRedditMentions.length && (
              <button className="prof-load-more" onClick={() => setVisibleRedditMentions(v => v + 10)}>
                Load More
              </button>
            )}
          </>
        )}
        <p className="prof-claim-note">
          Are you {identity.name}? <Link to="/faq#professors">Correct or remove this page</Link>.
        </p>
      </section>

      <Footer />
      {RATE_ENABLED && <RatePopup key={identity.slug} slug={identity.slug} profName={identity.name} reviewsRef={reviewsRef} cardRef={rateCardRef} heroRef={heroRateRef} cardShown={reviewTab === 'students' && showRateCard} suppressed={profileShown} onDecided={shown => setRateGate(shown ? 'shown' : 'clear')} />}
      {/* Its own key: sharing RatePopup's key stopped the rate popup from ever showing. */}
      <ProfilePopup key={`profile-${identity.slug}`} sectionRef={reviewsRef} gate={rateGate} onOpen={() => setProfileShown(true)} avoidRef={heroRateRef} />
      <button
        className={`prof-back-to-top ${showBackToTop ? 'visible' : ''}`} 
        onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} 
        aria-label="Back to top"
      >
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <polyline points="18 15 12 9 6 15" />
        </svg>
      </button>
    </div>
  );
};

export default Professor;
