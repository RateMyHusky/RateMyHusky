// Ask logs each question with the account id, and no IP (ask_log: the account id is cleared
// with llm_calls after 30 days and the row kept, ASK_LOG_IDENTITY_DAYS and ASK_LOG_KEEP_FROM in server.py) and sends questions to Groq. The Privacy Policy and
// Terms describe Ask while this is true; keep them in step with what ask_log stores.
// This flag gates the floating Ask widget, the ban-appeal feedback option and the Ask text
// in the Privacy Policy and Terms. The backend serves Ask regardless of it.
export const ASK_ENABLED = true;

// Reviews & Mentions on the professor page counts questionnaire comments plus Reddit mentions.
// Hidden while false. Avg Hrs / Week is always shown on both pages and reads "—" until ratings
// report hours.
export const SHOW_SURVEY_STATS = false;

// The first term the course-schedule history covers: scraper/banner_scrape.py's
// DEFAULT_SINCE_TERM (202210). The FAQ and Privacy Policy state it; change it here
// when the backfill floor moves.
export const BANNER_SINCE = 'Fall 2021';

// The /rate form, the professor page's rate button, prompts and reviews tab, and the rating text
// in the FAQ, Privacy Policy and Terms. Live everywhere since the v2.2.0 launch.
export const RATE_ENABLED = true;

// The day the weekly data refresh runs (.github/workflows/data-refresh.yml cron, 10:00 UTC
// Sunday). The /rate thank-you step names it; change both together.
export const REFRESH_DAY = 'Sunday';
