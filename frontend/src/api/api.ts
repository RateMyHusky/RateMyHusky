import { chatBodyOrError } from '../utils/askWidget';

const API_BASE = import.meta.env.VITE_API_URL || "";

/* ---- Types ---- */
export interface Stat {
  label: string;
  value: string;
}

export interface Professor {
  slug: string;
  name: string;
  dept: string;
  rmpRating: number | null;
  /** The RateMyHusky rating avgRating blends in; null without RateMyHusky ratings. */
  rmhRating?: number | null;
  avgRating: number;
  /** Ratings behind avgRating: what the leaderboard's floor gates on and the ranking weights by. */
  totalReviews?: number;
  /** Written reviews. Unused by the leaderboard. */
  totalComments?: number;
}

export interface RandomProfessor {
  name: string;
  dept: string;
  college: string;
}

/* ---- Professor page (/full, version 2) ----
   `summary` holds the blended numbers every page shows; `sources.<name>` holds what
   each source measured; `courses` has one row per course the ratings name. */

export interface ProfessorIdentity {
  slug: string;
  name: string;
  department: string;
  /** The department's /departments page, or null when it has none (no rated professors, or another spelling holds the slug). */
  departmentSlug?: string | null;
  college: string | null;
  imageUrl: string | null;
  focusX: number;
  focusY: number;
}

export interface SourceSummary {
  rating: number | null;
  numRatings: number;
}

export interface ProfessorSummary {
  rating: number | null;
  difficulty: number | null;
  wouldTakeAgainPct: number | null;
  numRatings: number;
  numComments: number;
  hoursPerWeek: number | null;
  bySource: Record<string, SourceSummary>;
}

export type RatingDistribution = Record<'1' | '2' | '3' | '4' | '5', number>;

export interface RmpData {
  /** False without RMP ratings; every number below is null then. */
  available: boolean;
  rating: number | null;
  difficulty: number | null;
  wouldTakeAgainPct: number | null;
  numRatings: number;
  professorUrl: string | null;
  ratingDistribution: RatingDistribution;
  gradeDistribution: Record<string, number>;
  reviews: ProfessorReview[];
}

export interface SurveyData {
  /** False without survey ratings; every number below is null then. */
  available: boolean;
  rating: number | null;
  numRatings: number;
  hoursPerWeek: number | null;
  ratingDistribution: RatingDistribution;
  gradeDistribution: Record<string, number>;
  /** Accepted /rate comments, newest first, at most 200. Never carries the grade.
   *  Missing from a /full cached before it shipped. */
  reviews?: SurveyReview[];
  /** Signed out only: how many comments the API held back (reviews is then []). */
  lockedReviews?: number;
  /** With lockedReviews: each held-back comment's course, for the course filter's count. */
  lockedCourses?: (string | null)[];
}

export interface SurveyReview {
  /** A keyed hash, not the row id: for anchors and reports. */
  id: string;
  course: string | null;
  /** "Fall 2025" when the class was big enough to show the term, else the year when the
   *  professor taught the course in 2+ terms that year, else "" (no date shown). */
  when: string;
  rating: number;
  comment: string;
}

export interface ProfessorCourse {
  code: string;
  /** The catalog name, else Banner's title. null when neither has one. */
  name: string | null;
  /** null on a course Banner says they taught but no one has rated. */
  rating: number | null;
  difficulty: number | null;
  /** 0 on a Banner-only course. */
  numRatings: number;
  ratingDistribution: RatingDistribution | null;
  /** Student-reported hours a week; null without student ratings. Absent from cached payloads built before it. */
  hoursPerWeek?: number | null;
  /** How many student ratings sit behind hoursPerWeek (the weight when courses combine). */
  numSurveyRatings?: number;
  /** Terms they taught it, newest first, at most 6 (NUBanner, Fall 2021 on). Empty without a Banner record. */
  terms: string[];
  lastTerm: string | null;
  /** The code has a course page to link to. Absent from payloads built before
   *  teaching history (deploy rollout, cached /full): fall back to `name != null`. */
  hasPage?: boolean;
}

/** A teaching award from a page Northeastern publishes; newest first. */
export interface TeachingAward {
  award: string;
  /** "Northeastern University" for the provost's award, else the college. */
  awardingBody: string;
  year: number;
  /** As the source prints it: "2022–23" for an academic year, "2024" for Khoury's. */
  yearLabel: string;
  sourceUrl: string;
}

export interface ProfessorPage {
  version: 2;
  identity: ProfessorIdentity;
  summary: ProfessorSummary;
  sources: { rmp: RmpData; survey: SurveyData };
  courses: ProfessorCourse[];
  redditMentions: RedditMention[];
  awards: TeachingAward[];
  /** The newest term Banner has them teaching; null when unknown (most instructors have no profile match). */
  lastTaught: string | null;
}

export interface ProfessorReview {
  /** Review id as text (too long for a JS number). */
  id?: string;
  course: string;
  courseCode: string | null;
  quality: number;
  difficulty: number;
  date: string;
  tags: string;
  attendance: string;
  grade: string;
  textbook: string;
  online_class: string;
  comment: string;
}

export interface RedditMention {
  body: string;
  sentiment: 'positive' | 'neutral' | 'negative' | null;
  sentiment_score: number | null;  // signed -1..+1 (negative=left, 0=neutral, positive=right)
  score: number | null;
  subreddit: string | null;
  permalink: string | null;
  created_utc: string | null;  // RFC-822 timestamp string from the backend (TIMESTAMPTZ → jsonify)
}

/* ---- Session caches (cleared on page refresh, keyed by slug/code) ---- */
const _courseCache = new Map<string, CourseDetail>();

const _profPageCache = new Map<string, ProfessorPage>();
/* Pages this tab just rated: the next /full skips the browser's HTTP cache (max-age=3600),
   so the rater sees their own review instead of the copy fetched before they saved. */
const _ratedProfPages = new Set<string>();

/* ---- Maintenance detection ----
   While maintenance mode is on, Vercel 307-redirects /api/* to
   /maintenance.html and fetch() follows it silently. If that happened,
   send this tab to the maintenance page and report true so callers bail. */
export function maintenanceGuard(res: Response): boolean {
  if (res.redirected && new URL(res.url).pathname === '/maintenance.html') {
    window.location.replace(res.url); // keeps ?mode=preview on previews
    return true;
  }
  return false;
}

/* A 401 to a request that carried the session token: the session may have ended elsewhere
   (signed out on another device, or expired). AuthContext listens and re-checks it. */
export const SESSION_REJECTED_EVENT = 'auth:rejected';

function sessionGuard(res: Response) {
  if (res.status === 401 && localStorage.getItem('auth_token')) {
    window.dispatchEvent(new Event(SESSION_REJECTED_EVENT));
  }
}

/* ---- Fetchers ---- */
export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/* A fetch that reports why it failed, so a page shows NotFound only for a real 404.
   status 0 = network failure or the maintenance redirect. */
export type Fetched<T> = { ok: true; data: T } | { ok: false; status: number };

async function fetchWithStatus<T>(path: string, signal?: AbortSignal, fresh = false): Promise<Fetched<T>> {
  try {
    return { ok: true, data: await get<T>(path, signal, fresh) };
  } catch (e) {
    return { ok: false, status: e instanceof ApiError ? e.status : 0 };
  }
}

/* Signed-in GETs revalidate on every call (cache: 'no-cache'), so each page view cost a
   request plus Vercel function CPU even when nothing had changed. These routes let the
   browser hold the response for the hour the backend allows (`max-age=3600`). `/courses/<code>`
   sends `Vary: Authorization` + `private` for a signed-in caller, so one account's copy is
   never served to another; the rest are identical for everyone. Everything else keeps
   no-cache (bookmarks, ratings, auth, anything per-user).
   `/professors/<slug>/full` is deliberately NOT here: signed-in callers get RateMyHusky comment
   text in it, and the backend pulls a moderated comment within a minute (data_version), which
   an hour-long browser copy would defeat. `fresh` still forces a refetch. */
const SIGNED_IN_CACHEABLE = /^\/api\/(stats|tags\/popular|professors\/[^/?]+\/tags|courses\/[^/?]+|departments|course-departments)(\?|$)/;

async function get<T>(path: string, signal?: AbortSignal, fresh = false): Promise<T> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem('auth_token');
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${path}`, { headers, cache: fresh || (token && !SIGNED_IN_CACHEABLE.test(path)) ? 'no-cache' : 'default', signal });
  if (maintenanceGuard(res)) throw new Error('Site is under maintenance');
  sessionGuard(res);
  if (!res.ok) throw new ApiError(res.status, `API ${res.status}: ${res.statusText}`);
  return res.json();
}

export const fetchStats = () => get<Stat[]>("/api/stats");

export const fetchColleges = () => get<string[]>("/api/colleges");

export const fetchGoatProfessors = (college: string, limit = 10) =>
  get<Professor[]>(`/api/goat-professors?college=${encodeURIComponent(college)}&limit=${limit}`);

export const fetchRandomProfessor = () => get<RandomProfessor>("/api/random-professor");

export interface WheelProfessor { name: string; slug: string; department: string | null }

/* A tap waits on this with the button disabled, so a hung request fails like any other. */
export const fetchWheelPool = () => get<{ professors: WheelProfessor[] }>('/api/wheel-pool', rateSignal());

/* Teaching-style tags (only ones 3+ reviews mention). Any failure gives an empty
   list, so the professor page never breaks over tags. */
export type ProfessorTag = { tag: string; count: number; reviewIds?: string[] };

export const fetchProfessorTags = (slug: string) =>
  get<ProfessorTag[]>(`/api/professors/${encodeURIComponent(slug)}/tags?v=2`).catch(() => [] as ProfessorTag[]);

export const fetchPopularTags = () =>
  get<ProfessorTag[]>('/api/tags/popular').catch(() => [] as ProfessorTag[]);

/* ---- Professor page fetchers ---- */
/* The Professor page's single round-trip. A signed-out visitor gets RateMyHusky comments
   held back, so the cache is keyed by slug and whether a token went with it; failures are
   not cached. A token the server rejected (expired) gets the signed-out page, which is cached
   as signed out, so signing in again fetches the comments. */
export async function fetchProfessorFull(slug: string, signal?: AbortSignal): Promise<Fetched<ProfessorPage>> {
  const key = `${slug}|${localStorage.getItem('auth_token') ? 'in' : 'out'}`;
  const cached = _profPageCache.get(key);
  if (cached) return { ok: true, data: cached };
  const fresh = _ratedProfPages.has(slug);
  const res = await fetchWithStatus<ProfessorPage>(`/api/professors/${encodeURIComponent(slug)}/full`, signal, fresh);
  if (res.ok) {
    _profPageCache.set(res.data.sources.survey.lockedReviews ? `${slug}|out` : key, res.data);
    _ratedProfPages.delete(slug);
  }
  return res;
}

/* ---- Search autocomplete ---- */
export interface ProfessorSuggestion {
  type: "professor";
  name: string;
  dept: string;
  rating: number | null;
  slug: string;
}

export interface CourseSuggestion {
  type: "course";
  code: string;
  name: string;
  dept: string;
}

export type SearchSuggestion = ProfessorSuggestion | CourseSuggestion;

/* Cached per page session by type|query (promise, so a repeat while the first is in flight shares
   it), for every search box. A failed request is dropped so the next try goes out again. */
const _suggestionCache = new Map<string, Promise<SearchSuggestion[]>>();
export const fetchSearchSuggestions = (query: string, type: string) => {
  const key = `${type}|${query.trim().toLowerCase()}`;
  let p = _suggestionCache.get(key);
  if (!p) {
    p = get<SearchSuggestion[]>(`/api/search?q=${encodeURIComponent(query)}&type=${encodeURIComponent(type)}`);
    if (_suggestionCache.size >= 200) _suggestionCache.clear();
    _suggestionCache.set(key, p);
    p.catch(() => { if (_suggestionCache.get(key) === p) _suggestionCache.delete(key); });
  }
  return p;
};

/* ---- Ask mode (Reddit RAG question path) ---- */
/* An answer card (backend rag/answer_cards.py): facts the site draws, plus one line per site
   that the model wrote. source_ids are the [N] quotes that belong to this professor or course. */
export type AskCard = {
  kind: 'professor' | 'course';
  name: string;
  department?: string | null;
  professor_slug?: string | null;
  course_code?: string | null;
  courses?: string[];
  recent_professors?: string[];
  rating?: number | null;
  difficulty?: number | null;
  would_take_again_pct?: number | null;
  total_reviews?: number | null;
  says: { source: 'rmp' | 'reddit'; text: string }[];
  /* Topic rows (point) or the two sides of a split opinion (side), in the model's order.
     Answers cached before topic rows have none and show `says` instead. */
  points?: { kind: 'point' | 'side'; label: string; text: string }[];
  /* A comparison's better choice, when enough ratings back it. */
  pick?: boolean;
  source_ids: number[];
};
export type AskCards = { summary: string; entities: AskCard[] };

export interface ChatSource {
  source_id: number;
  snippet: string;
  permalink: string;
  subreddit: string;
  professor_slug?: string | null;
  course_code?: string | null;
  source?: string | null;
  /* The course a review is for, and the year it was written, when known. */
  course?: string | null;
  year?: number | null;
}

export interface ChatProfessorMatch {
  name: string;
  department: string;
  pick?: string;
  /** The professor's slug: sent back with the pick, so it reaches this professor even
      when another has the same name. Absent on course matches. */
  slug?: string;
  /** What tells this professor apart from another with the same name (middle name,
      department, main course); only set when the names collide. */
  detail?: string;
}

/* warning: shown above any reply, e.g. after a question Ask turned away (a strike). */
export type ChatResponse = { warning?: string } & (
  /* asked_as (on any reply): the question as Ask answered it, when the page or the question
     before it changed it ("…Follow-up: does he curve?"). The widget sends it back as previous. */
  | { mode: 'question'; answer: string; sources: ChatSource[]; cited?: number[]; professor_slug: string | null; course_code: string | null; disclaimer: string; entities?: { name: string; professor_slug?: string | null; course_code?: string | null; corrected_from?: string }[]; cards?: AskCards; asked_as?: string }
  | { mode: 'disambiguation'; message: string; matches: ChatProfessorMatch[]; ambiguous?: string }
  | { mode: 'out_of_scope' | 'thin_data' | 'keyword'; banner?: string; message?: string; comments: unknown[]; professors: unknown[] }
  | { mode: 'course_list'; answer: string; topic?: string;
      courses: { code: string; name: string; department?: string; rating?: number | null;
        /* A ranking's score on its metric and how many ratings it rests on. */
        value?: number | null; ratings?: number | null }[];
      metric?: 'rating' | 'difficulty'; direction?: 'asc' | 'desc';
      disclaimer: string }
  /* Ask's course_teachers tool: the professors students have rated for one course, from the
     catalog (no AI-written text). corrected_from: what was typed when it wasn't the course. */
  | { mode: 'course_teachers'; message: string; course_code: string; course_name?: string;
      teachers: { name: string; slug?: string | null; rating: number; difficulty?: number | null; num_ratings?: number; last_reviewed?: string; teaching_next?: boolean }[];
      /* The coming term Banner lists professors for, when it lists any: teaching_next marks them. */
      upcoming_term?: string;
      corrected_from?: string }
  | { mode: 'site_help'; id: string; title: string; answer: string; links: { label: string; href: string }[]; menu?: { id: string; title: string; group?: string }[] }
  | { mode: 'site_help_choice'; message: string; options: { id: string; title: string }[] }
  | { mode: 'error'; message: string });

/* Ask does its own fetch instead of get<T>(): get() throws on any non-2xx, but Ask must read
   the 401 body and the various 200 modes. Returns a synthetic error on network failure so the
   caller never has to try/catch. */
async function postChat(payload: Record<string, string | boolean | string[] | AskPage>): Promise<{ status: number; body: ChatResponse }> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const token = localStorage.getItem('auth_token');
  if (token) headers['Authorization'] = `Bearer ${token}`;
  try {
    // POST, not a query string, so the question stays out of server access logs.
    const res = await fetch(`${API_BASE}/api/chat`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      cache: 'no-cache',
    });
    if (maintenanceGuard(res)) throw new Error('Site is under maintenance');
    // No sessionGuard: ending the session clears the Ask transcript, which would take the
    // question and its "Sign in" reply off the screen as soon as they appeared.
    const body = chatBodyOrError(await res.json());
    return { status: res.status, body };
  } catch {
    return { status: 0, body: { mode: 'error', message: 'Something went wrong — try again.' } };
  }
}

/* The professor or course page a question was asked on: the server answers a question that
   names no one ("does he curve?") about it. */
export type AskPage = { professor: string } | { course: string };

/* skipHelp: the user tapped "No, other" on the site-help prompt, so go straight to the LLM.
   picks: professors picked from disambiguation replies for this question (slugs).
   page: the page the question was asked on (askPage).
   previous: the question answered just before, as Ask understood it (previousQuestion). */
export type AskOptions = { skipHelp?: boolean; picks?: string[]; page?: AskPage; previous?: string };
export const askChat = (q: string, { skipHelp = false, picks = [], page, previous }: AskOptions = {}) =>
  postChat({ q, ...(skipHelp ? { skip_help: true } : {}), ...(picks.length ? { professor_slugs: picks } : {}),
             ...(page ? { page } : {}), ...(previous ? { previous } : {}) });

/* Questions to suggest for a professor or course, from what its reviews talk about (no model
   call, no sign-in). [] on any failure: the widget keeps its defaults. */
export async function askSuggestions(target: AskPage): Promise<string[]> {
  const params = new URLSearchParams('professor' in target ? { professor: target.professor } : { course: target.course });
  try {
    const res = await fetch(`${API_BASE}/api/ask/suggestions?${params}`);
    if (!res.ok) return [];
    const body: unknown = await res.json();
    const qs = (body as { questions?: unknown })?.questions;
    return Array.isArray(qs) ? qs.filter((q): q is string => typeof q === 'string' && q.length > 0 && q.length <= 120) : [];
  } catch {
    return [];
  }
}

/* Fetch a canned site-help answer by id. Nothing is logged: it never reaches the LLM. */
export const askHelp = (id: string) => postChat({ help_id: id });

/* ---- Professor catalog (browse page) ---- */
export interface CatalogProfessor {
  name: string;
  slug: string;
  department: string;
  college: string;
  avgRating: number | null;
  rmpRating: number | null;
  totalReviews: number;
  totalComments: number;
  wouldTakeAgainPct: number | null;
  imageUrl: string | null;
  focusX: number;
  focusY: number;
}

export interface CatalogResponse {
  professors: CatalogProfessor[];
  total: number;
  page: number;
  totalPages: number;
}

export interface CatalogCourse {
  code: string;
  name: string;
  department: string;
  avgRating: number | null;
  /** Ratings behind avgRating. Optional: the bookmarks payload doesn't carry it. */
  numRatings?: number;
}

export interface CourseCatalogResponse {
  courses: CatalogCourse[];
  total: number;
  page: number;
  totalPages: number;
}

export interface CourseSummary {
  rating: number | null;
  difficulty: number | null;
  numRatings: number;
  hoursPerWeek: number | null;
  bySource: Record<string, SourceSummary>;
}

export interface CourseProfessor {
  slug: string;
  name: string;
  imageUrl: string | null;
  focusX: number;
  focusY: number;
  /** This professor's ratings for this course only. */
  rating: number | null;
  difficulty: number | null;
  numRatings: number;
  /** Hours a week from their RateMyHusky ratings of this course; null without any. */
  hoursPerWeek: number | null;
  /** The newest term Banner has them teaching this course, never one that hasn't started;
   *  null without a Banner record. */
  lastTerm: string | null;
  avgClassSize: number | null;
}

export interface CourseCatalog {
  description: string | null;
  credits: string | null;
  prerequisites: string | null;
  corequisites: string | null;
  nupath: string[];
}

/** The other end of a redesign link (CS3500 → CS3100). */
export interface HistoryCourseLink {
  code: string;
  name: string | null;
  since: string;
  /** The code has a course page to link to. */
  hasPage: boolean;
}

export interface RecentInstructor {
  /** null for an instructor with no professor profile: an initials card with no link. */
  slug: string | null;
  name: string;
  imageUrl: string | null;
  focusX: number;
  focusY: number;
  /** Their rating for this course; null when unrated. */
  rating: number | null;
  /** Terms they taught it in the last year, newest first. */
  terms: string[];
  /** Their ratings of this course: 0 with none, null when unmatched. */
  numRatings: number | null;
  /** Their catalog-wide would-take-again; null with no profile. 0% is real. */
  wouldTakeAgainPct: number | null;
}

/** NUBanner history (Fall 2021 on). The payload also carries instructors[]; the page reads recentInstructors. */
export interface CourseHistory {
  /** "Fall and Spring", "New", "Not offered recently"…; null for a retired code with only a successor link. */
  pattern: string | null;
  /** The pattern window's academic years, oldest first, keyed by the year they end (2026 is 2025–26), and
   *  the window years each season ran. first: the course's first academic year. null until the scraper stores them. */
  offeringYears: {
    window: number[];
    first: number;
    fall: number[];
    spring: number[];
    summer1: number[];
    summer2: number[];
    summer: number[];
  } | null;
  /** The oldest term Banner has it in ("Fall 2025"). */
  firstOffered: string | null;
  lastOffered: string | null;
  offeredNow: string[];
  creditHours: string | null;
  typicalClassSize: number | null;
  /** Taught it in the 12 months up to the term in progress, newest first, at most 10. */
  recentInstructors: RecentInstructor[];
  /** The next semester ("Spring 2027") when Banner already lists who teaches it; null otherwise.
   *  Missing from a payload cached before it shipped. */
  nextTerm?: string | null;
  /** Who Banner has teaching it in nextTerm; [] when nextTerm is null. */
  nextInstructors?: Omit<RecentInstructor, 'terms'>[];
  replacedBy: HistoryCourseLink | null;
  replaces: HistoryCourseLink | null;
}

export interface CourseDetail {
  code: string;
  name: string;
  department: string;
  catalog: CourseCatalog | null;
  summary: CourseSummary;
  professors: CourseProfessor[];
  history: CourseHistory | null;
}

export type ProfessorSort = 'alpha' | 'alpha_desc' | 'rating' | 'rating_asc' | 'comments' | 'ratings';

export function fetchProfessorsCatalog(params: {
  q?: string;
  college?: string;
  dept?: string;
  tags?: string;
  minRating?: number;
  maxRating?: number;
  minReviews?: number;
  maxReviews?: number;
  sort?: ProfessorSort;
  page?: number;
  limit?: number;
}): Promise<CatalogResponse> {
  const sp = new URLSearchParams();
  if (params.q) sp.set('q', params.q);
  if (params.college) sp.set('college', params.college);
  if (params.dept) sp.set('dept', params.dept);
  if (params.minRating) sp.set('minRating', String(params.minRating));
  if (params.maxRating !== undefined && params.maxRating < 5) sp.set('maxRating', String(params.maxRating));
  if (params.minReviews) sp.set('minReviews', String(params.minReviews));
  if (params.maxReviews !== undefined) sp.set('maxReviews', String(params.maxReviews));
  if (params.sort) sp.set('sort', params.sort);
  if (params.page) sp.set('page', String(params.page));
  if (params.limit) sp.set('limit', String(params.limit));
  if (params.tags) sp.set('tags', params.tags);
  return get<CatalogResponse>(`/api/professors-catalog?${sp.toString()}`);
}

/** Joins multi-select dept/college filter values. Not ",": department names
 *  carry commas ("Lang, Literature and Culture"). Must match FILTER_SEPARATOR
 *  in backend/server.py. */
export const FILTER_SEPARATOR = '|';

export const fetchDepartments = (college?: string) => {
  const sp = new URLSearchParams();
  if (college) sp.set('college', college);
  return get<string[]>(`/api/departments?${sp.toString()}`);
};

export const fetchCourseDepartments = () => get<string[]>('/api/course-departments');

export type CourseSort = 'alpha' | 'alpha_desc' | 'rating' | 'rating_asc' | 'ratings' | 'recent';

export function fetchCoursesCatalog(params: {
  q?: string;
  dept?: string;
  minRating?: number;
  maxRating?: number;
  sort?: CourseSort | 'sections';
  page?: number;
  limit?: number;
  rated?: boolean;
}): Promise<CourseCatalogResponse> {
  const sp = new URLSearchParams();
  if (params.q) sp.set('q', params.q);
  if (params.dept) sp.set('dept', params.dept);
  if (params.minRating) sp.set('minRating', String(params.minRating));
  if (params.maxRating !== undefined && params.maxRating < 5) sp.set('maxRating', String(params.maxRating));
  if (params.sort) sp.set('sort', params.sort);
  if (params.page) sp.set('page', String(params.page));
  if (params.limit) sp.set('limit', String(params.limit));
  if (params.rated) sp.set('rated', '1');
  return get<CourseCatalogResponse>(`/api/courses-catalog?${sp.toString()}`);
}

export async function submitFeedback(payload: {
  feedbackType: string;
  description: string;
  email?: string;
  turnstileToken?: string;
  accountSub?: string;
}): Promise<void> {
  const res = await fetch(`${API_BASE}/api/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (maintenanceGuard(res)) throw new Error("Site is under maintenance");
  sessionGuard(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `API ${res.status}`);
  }
}

/* ---- Student ratings (/rate) ---- */
export interface RateStart { opened: string; deviceToken: string; counter: number | null }
export interface RatedCourse {
  /* pending: the course is still awaiting review, so the form resends it as a new course. */
  code: string; name: string | null; pending: boolean; term: string | null;
  /* difficulty: null for a rating from before the form asked it. */
  rating: number; difficulty: number | null; hours: string; grade: string | null; comment: string;
}
export interface RateProfessorContext { ratedCourses: RatedCourse[] }
export interface RateSubmission {
  professor: { slug: string } | { name: string; department: string | null };
  course: { code: string } | { code: string; name: string };
  term: string;
  rating: number;
  difficulty: number;
  hours: string;
  grade: string | null;
  comment: string;
  opened: string;
  deviceToken: string | null;
  website: string;
  turnstileToken: string;
}
export type BlockRule = 'email' | 'link' | 'phone' | 'promo' | 'mash';
const BLOCK_RULES: readonly string[] = ['email', 'link', 'phone', 'promo', 'mash'];

/* A rule-blocked comment (422) also carries the rule and the text it matched. */
export type RateSubmitResult =
  | { ok: true; counter: number | null }
  | { ok: false; status: number; error: string; rule?: BlockRule; matches?: string[] };

/* The form waits on start, the context and the professor before it shows courses, so a hung request fails like any other. */
const RATE_WAIT_MS = 10000;
/* The course name field waits on suggestions, so they get a short wait and no retry. */
const SUGGEST_WAIT_MS = 3000;

/* AbortSignal.timeout needs Safari 16, so the timer is set by hand. */
function rateSignal(ms = RATE_WAIT_MS): AbortSignal {
  const abort = new AbortController();
  setTimeout(() => abort.abort(), ms);
  return abort.signal;
}

/* One retry, so a slow cold start of the backend doesn't end the form. */
async function rateGet(url: string, headers: Record<string, string>): Promise<Response> {
  try {
    return await fetch(url, { headers, signal: rateSignal() });
  } catch {
    return fetch(url, { headers, signal: rateSignal() });
  }
}

export const fetchRateProfessor = (slug: string) => fetchProfessorFull(slug, rateSignal());

/* The localStorage mirror of the device token goes in a header so it stays out of access logs. */
export async function startRating(deviceMirror: string | null): Promise<RateStart> {
  const res = await rateGet(`${API_BASE}/api/rate/start`, deviceMirror ? { "X-Rmh-Device": deviceMirror } : {});
  if (maintenanceGuard(res)) throw new Error("Site is under maintenance");
  if (!res.ok) throw new Error(`API ${res.status}`);
  return res.json();
}

function rateAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem('auth_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/* The rate calls' 401: the form re-checks the session and, if it ended, keeps the draft. */
export class SignInExpired extends Error {}

export async function fetchRateContext(slug: string): Promise<RateProfessorContext | null> {
  const res = await rateGet(`${API_BASE}/api/rate/professors/${encodeURIComponent(slug)}`, rateAuthHeaders());
  if (maintenanceGuard(res)) throw new Error("Site is under maintenance");
  if (res.status === 401) throw new SignInExpired("API 401");
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`API ${res.status}`);
  return res.json();
}

/* Near matches for a typed code that isn't a known course. Never blocks the form, so any error is no suggestions. */
export async function fetchCourseSuggestions(code: string, slug: string | null): Promise<{ code: string; name: string | null }[]> {
  try {
    const params = new URLSearchParams({ code });
    if (slug) params.set("slug", slug);
    const res = await fetch(`${API_BASE}/api/rate/course-suggestions?${params}`, { signal: rateSignal(SUGGEST_WAIT_MS) });
    if (!res.ok) return [];
    return (await res.json()).suggestions;
  } catch {
    return [];
  }
}

/* status 0 = network failure or the maintenance redirect. */
export async function submitRating(body: RateSubmission): Promise<RateSubmitResult> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/rate`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...rateAuthHeaders() },
      body: JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, error: "" };
  }
  if (maintenanceGuard(res)) return { ok: false, status: 0, error: "" };
  const data = await res.json().catch(() => ({}));
  if (!res.ok) return {
    ok: false, status: res.status, error: typeof data.error === "string" ? data.error : "",
    rule: BLOCK_RULES.includes(data.rule) ? data.rule : undefined,
    matches: Array.isArray(data.matches) ? data.matches.filter((m: unknown) => typeof m === "string") : undefined,
  };
  if ("slug" in body.professor) {
    _profPageCache.delete(`${body.professor.slug}|in`);
    _profPageCache.delete(`${body.professor.slug}|out`);
    _ratedProfPages.add(body.professor.slug);
  }
  return { ok: true, counter: typeof data.counter === "number" ? data.counter : null };
}

/* ---- Bookmarks ---- */
export interface BookmarksResponse {
  professors: (CatalogProfessor & { bookmarkedAt: string })[];
  courses: (CatalogCourse & { bookmarkedAt: string })[];
}

export const fetchBookmarks = () => get<BookmarksResponse>('/api/bookmarks');

function bookmarkAuthHeaders(): Record<string, string> {
  const token = localStorage.getItem('auth_token');
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

export async function addBookmark(itemType: 'professor' | 'course', itemKey: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/bookmarks`, {
    method: 'POST',
    headers: bookmarkAuthHeaders(),
    body: JSON.stringify({ itemType, itemKey }),
  });
  if (maintenanceGuard(res)) throw new Error('Site is under maintenance');
  sessionGuard(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `API ${res.status}`);
  }
}

export async function removeBookmark(itemType: 'professor' | 'course', itemKey: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/bookmarks`, {
    method: 'DELETE',
    headers: bookmarkAuthHeaders(),
    body: JSON.stringify({ itemType, itemKey }),
  });
  if (maintenanceGuard(res)) throw new Error('Site is under maintenance');
  sessionGuard(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `API ${res.status}`);
  }
}

/* ---- Student profile ---- */
export interface ProfileStatus {
  exists: boolean;
  optedOut: boolean;
}

export interface ProfileAnswers {
  gradYear: number | null;
  majors: string[];
  minors: string[];
}

export interface PageView {
  itemType: 'professor' | 'course';
  itemKey: string;
  visibleSeconds: number;
  reachedSection: boolean;
  courseFilter: string | null;
}

export const fetchProfileStatus = () => get<ProfileStatus>('/api/profile');

export async function saveProfile(a: ProfileAnswers): Promise<void> {
  const res = await fetch(`${API_BASE}/api/profile`, {
    method: 'PUT',
    headers: bookmarkAuthHeaders(),
    body: JSON.stringify(a),
  });
  if (maintenanceGuard(res)) throw new Error('Site is under maintenance');
  sessionGuard(res);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error ?? `API ${res.status}`);
  }
}

/* Fire and forget: keepalive lets it finish while the page unloads, and a failed view is simply lost. */
export function sendPageView(v: PageView): void {
  fetch(`${API_BASE}/api/views`, {
    method: 'POST',
    headers: bookmarkAuthHeaders(),
    body: JSON.stringify(v),
    keepalive: true,
  }).catch(() => {});
}

/* ---- Department hub pages ---- */
export interface HubDepartment {
  slug: string;
  name: string;
  professorCount: number;
  avgRating: number | null;
}

export interface DepartmentsHubResponse {
  departments: HubDepartment[];
  total: number;
}

export const fetchDepartmentsHub = () => get<DepartmentsHubResponse>('/api/departments/hub');

export interface DepartmentProfessor {
  name: string;
  slug: string | null;
  avgRating: number | null;
  difficulty: number | null;
  wouldTakeAgainPct: number | null;
  totalRatings: number;
}

export interface DepartmentDetail {
  name: string;
  slug: string;
  professorCount: number;
  avgRating: number | null;
  professors: DepartmentProfessor[];
}

export const fetchDepartmentDetail = (slug: string) =>
  fetchWithStatus<DepartmentDetail>(`/api/departments/${encodeURIComponent(slug)}`);

/* Same payload for every visitor, so cached by code alone; failures are not cached. */
export async function fetchCourseData(code: string): Promise<Fetched<CourseDetail>> {
  const cached = _courseCache.get(code);
  if (cached) return { ok: true, data: cached };
  const res = await fetchWithStatus<CourseDetail>(`/api/courses/${encodeURIComponent(code)}`);
  if (res.ok) _courseCache.set(code, res.data);
  return res;
}