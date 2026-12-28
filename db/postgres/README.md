# PostgreSQL schema

The production database is PostgreSQL 16 with the pgvector extension, on an
Oracle Cloud VM (US East – Ashburn). These files are the schema's single source
of truth: the application and the loaders never create or alter tables on
PostgreSQL. `scraper/load_banner.py`, `scraper/match_banner_instructors.py` and
`scraper/load_catalog.py` check that the tables and columns they use exist
(`scraper/schema_check.py`) and stop with a list of what is missing; they only
create tables on the SQLite stage files and in tests. The one exception is
`backend/moderate_backfill.py`, which adds the `mod_*` columns when run, so
running it against production changes the schema; update `02_tables.sql` if you do.

| File | Run as | When |
|---|---|---|
| `00_extensions.sql` | `postgres` superuser | first (needs `postgresql-16-pgvector`) |
| `02_tables.sql` | `appuser` | before loading data — columns and primary keys only |
| `03_constraints.sql` | `appuser` | after loading data — indexes, unique indexes, CHECKs, the FK |
| `reset_sequences.sql` | `appuser` | after loading data — moves every identity counter past `max(id)` |

Fresh server, in order:

```bash
sudo -u postgres psql -d appdb -v ON_ERROR_STOP=1 -f 00_extensions.sql
psql "$PG_URL" -v ON_ERROR_STOP=1 -f 02_tables.sql
python backend/restore_db.py <dump.sql.gz> --all --yes   # or another data load
psql "$PG_URL" -v ON_ERROR_STOP=1 -f 03_constraints.sql
psql "$PG_URL" -f reset_sequences.sql
```

`backend/tests/pg/` applies 00, 02 and 03 to a scratch database on every run, so
a change here is exercised by the integration tests.

## Browsing the database from VS Code

Developers get their own login, sent privately along with the server address.
Never put either in a file in this repo.

| Login | Can do | Use it for |
|---|---|---|
| `reader` | `SELECT` only; every transaction is read-only and a query stops after 30 s | browsing data, writing and checking queries |
| `writer` | everything `appuser` can, including `ALTER` and `DROP` | data fixes you have agreed with the team |

Both are the production database. Start with `reader`, and connect as `writer`
only for the change you need to make. Schema changes still go through the SQL
files in this folder, not through edits made by hand in VS Code.

1. Install the **PostgreSQL** extension from Microsoft (`ms-ossdata.vscode-pgsql`).
2. Open the PostgreSQL view in the Activity Bar, hover over the **Connections**
   header and click **+** (**Add New Connection**). You can also run
   **PGSQL: Add New Connection** from the Command Palette.
3. On the **Parameters** tab, fill in:
   - **Server name**: the server address you were sent
   - **Authentication Type**: Password
   - **User name** and **Password**: your login. Tick **Save Password** if you like:
     VS Code keeps it in your operating system's credential manager, not in a
     settings file.
   - **Database name**: `appdb`. Left blank, the extension connects to a default
     database, and the server refuses every database except `appdb`.
   - **Connection Name**: anything, for example `RateMyHusky (reader)`
4. Click **Advanced** and set:
   - **Scope**: **User**. Workspace scope writes the connection to
     `.vscode/settings.json`, which is checked into this repo.
   - **Port**: `5432`
   - **SSL** section → **SSL mode**: **Require**. The server refuses connections
     without SSL.
5. Click **Test Connection**, then **Save & Connect**. Expand the connection in
   the **Connections** tree to browse the tables in the `public` schema, and
   right-click it to open a query editor.

You can paste a connection string into the **Connection String** tab instead:
`postgresql://<user>@<server>:5432/appdb?sslmode=require`. Leave the password out
and type it when VS Code prompts you. Even then, check under **Advanced** that
Scope is User and SSL mode is Require.

The extension's Copilot integration can run SQL over an open connection. Use it
over a `reader` connection, not `writer`.

If the connection fails:

- `no pg_hba.conf entry ... database "postgres"`: **Database name** is blank or
  wrong. Set it to `appdb`.
- `no pg_hba.conf entry ... no encryption`: SSL is off. Set **SSL mode** to **Require**.
- `password authentication failed`: the user name or password is wrong. Ask for
  your login to be checked or reset.
- `canceling statement due to statement timeout` (as `reader`): the query took
  longer than 30 s. Add a `LIMIT` or a narrower `WHERE`.

## Schema changes since the migration

The NUBanner teaching-history code added a table and five columns, and review
tags added three tables, after the production database was loaded; the term-track
colleges added `banner_course_instructors.instructor_keys`. `02_tables.sql` already declares them (the
columns last in their tables, where `ADD COLUMN` puts them). A database loaded
before this needs the following, which the loaders no longer run for you. Run it
once at cutover:

```sql
CREATE TABLE IF NOT EXISTS public.banner_roster_duplicates (
    term_code TEXT NOT NULL,
    instructor_key TEXT NOT NULL,
    CONSTRAINT banner_roster_duplicates_pkey PRIMARY KEY (term_code, instructor_key)
);
ALTER TABLE public.banner_sections ADD COLUMN IF NOT EXISTS part_of_term TEXT;
ALTER TABLE public.banner_course_offerings
    ADD COLUMN IF NOT EXISTS summer1_years BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS summer2_years BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS first_term_label TEXT,
    ADD COLUMN IF NOT EXISTS offering_years TEXT;
ALTER TABLE public.banner_course_instructors ADD COLUMN IF NOT EXISTS instructor_keys TEXT;
CREATE TABLE IF NOT EXISTS public.review_tags (
    source TEXT NOT NULL,
    source_id BIGINT NOT NULL,
    tag TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT review_tags_pkey PRIMARY KEY (source, source_id, tag)
);
CREATE TABLE IF NOT EXISTS public.review_tags_processed (
    source TEXT NOT NULL,
    source_id BIGINT NOT NULL,
    taxonomy_version BIGINT NOT NULL DEFAULT 1,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT review_tags_processed_pkey PRIMARY KEY (source, source_id)
);
CREATE TABLE IF NOT EXISTS public.professor_tags (
    name_key TEXT NOT NULL,
    tag TEXT NOT NULL,
    review_count BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT professor_tags_pkey PRIMARY KEY (name_key, tag)
);
CREATE INDEX IF NOT EXISTS professor_tags_tag ON public.professor_tags (tag ASC, review_count DESC);
ALTER TABLE public.professors ADD COLUMN IF NOT EXISTS origin TEXT NOT NULL DEFAULT 'rmp';
ALTER TABLE public.banner_course_offerings ADD COLUMN IF NOT EXISTS term_labels TEXT;
```

`banner_course_offerings.term_labels` lists every term a course ran, so the course page's Last Taught can skip a term that hasn't started without losing one that ran with only TBA sections. Run the ALTER before deploying: without the column the course-history query fails and the history build's schema check refuses to run. It stays NULL until the next history build fills it, and the page uses its instructors' terms until then.

Banner-only professors record which source first created each professor in `professors.origin` (`'rmp'`, `'banner'`, or `'survey'`, created by `review_ratings.py approve-professor`). It is never updated, so a Banner-created professor that later gains an RMP link keeps `'banner'`. Run the ALTER before deploying: without the column the new `pipeline.run` fails at the Banner insert, after `apply_roster` has already committed.

Ask records every model request a question made in `ask_log.llm_calls`, and the hourly
job clears account ids and, after 180 days, model calls through the partial indexes
`al_identified` and `al_has_calls`. Run this before
deploying: without the column every Ask log write fails, and `_chat_write` swallows the
error, so questions (and the strikes counted from them) are silently not stored.

```sql
ALTER TABLE public.ask_log ADD COLUMN IF NOT EXISTS llm_calls JSONB NULL;
CREATE INDEX IF NOT EXISTS al_identified ON public.ask_log (created_at) WHERE session_token IS NOT NULL;
CREATE INDEX IF NOT EXISTS al_has_calls ON public.ask_log (created_at) WHERE llm_calls IS NOT NULL;
```

Signing out is recorded in `session_revocations`. Run this before deploying: without the
table sign-outs are not saved, so they are undone by the next restart.

```sql
CREATE TABLE IF NOT EXISTS public.session_revocations (
    user_sub TEXT NOT NULL,
    revoked_before TIMESTAMPTZ NOT NULL,
    CONSTRAINT session_revocations_pkey PRIMARY KEY (user_sub)
);
```

Until they run, the course-history query in `backend/teaching_history.py` fails
on the missing columns, the Banner loader and matcher stop at start-up naming
the missing table or column, and the tags routes and `pipeline.review_tags` fail
on the missing tag tables.

The student rating form added three tables: `survey_ratings`, plus
`survey_pending_professors` and `survey_pending_courses` for professors and
courses a student typed in that aren't in the catalog yet. `02_tables.sql` and
`03_constraints.sql` declare them. Run this once before deploying. The CHECKs use
plain `ADD CONSTRAINT`, which has no `IF NOT EXISTS`, so a second run fails on the
first CHECK that already exists. `NULLS NOT DISTINCT` needs PostgreSQL 15 or later.

Deploy order:

1. Run the SQL below as `appuser` (or after `SET ROLE appuser`) with
   `psql -1 -v ON_ERROR_STOP=1`. The `ADD CONSTRAINT` lines aren't rerunnable
   after a partial failure.
2. Confirm `PROXY_SECRET`, `TURNSTILE_SECRET_KEY` and `OPENAI_API_KEY` are set on
   Railway. Without `PROXY_SECRET` every student shares Vercel's edge address, so
   the IP bursts add up across everyone and ratings get held. `OPENAI_API_KEY`
   runs on OpenAI's free tier, which in practice allows about 3,300 tokens a day
   (see the top of `backend/moderation.py`). Don't bulk-test against it: while it's empty,
   every rating with a comment is held as `moderation_unavailable`.
3. Set `IPINFO_TOKEN`.
4. Set `RATING_SECRET` last. Until it's set, the rating routes return 503.

```sql
CREATE TABLE IF NOT EXISTS public.survey_ratings (
    id UUID NOT NULL,
    professor_slug TEXT NULL,
    pending_professor_id UUID NULL,
    course_code TEXT NULL,
    pending_course_id UUID NULL,
    term_label TEXT NULL,
    rating BIGINT NOT NULL,
    hours TEXT NOT NULL,
    grade TEXT NULL,
    comment TEXT NULL,
    comment_hash TEXT NULL,
    status TEXT NOT NULL,
    hold_reasons TEXT NULL,
    device_hash TEXT NOT NULL,
    new_device BOOLEAN NOT NULL,
    ip_hash TEXT NULL,
    ip_prefix_hash TEXT NULL,
    network_type TEXT NOT NULL,
    fill_seconds BIGINT NULL,
    collection TEXT NOT NULL DEFAULT 'turnstile+device',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    account_hash TEXT NULL,
    CONSTRAINT survey_ratings_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.survey_pending_professors (
    id UUID NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    department TEXT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    resolved_slug TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT survey_pending_professors_pkey PRIMARY KEY (id)
);
CREATE TABLE IF NOT EXISTS public.survey_pending_courses (
    id UUID NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    resolved_code TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT survey_pending_courses_pkey PRIMARY KEY (id)
);
CREATE INDEX IF NOT EXISTS survey_ratings_pair    ON public.survey_ratings (professor_slug, course_code);
CREATE INDEX IF NOT EXISTS survey_ratings_created ON public.survey_ratings (created_at);
CREATE INDEX IF NOT EXISTS survey_ratings_ip      ON public.survey_ratings (ip_hash);
CREATE INDEX IF NOT EXISTS survey_ratings_prefix  ON public.survey_ratings (ip_prefix_hash);
CREATE INDEX IF NOT EXISTS survey_ratings_comment ON public.survey_ratings (comment_hash);
CREATE UNIQUE INDEX IF NOT EXISTS survey_ratings_one_per_device ON public.survey_ratings
    (device_hash, professor_slug, pending_professor_id, course_code, pending_course_id) NULLS NOT DISTINCT
    WHERE account_hash IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS survey_ratings_one_per_account ON public.survey_ratings
    (account_hash, professor_slug, pending_professor_id, course_code, pending_course_id) NULLS NOT DISTINCT
    WHERE account_hash IS NOT NULL;
ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_rating CHECK (rating BETWEEN 1 AND 5);
ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_status CHECK (status IN ('accepted', 'held'));
ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_professor
    CHECK (professor_slug IS NOT NULL OR pending_professor_id IS NOT NULL);
ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_course
    CHECK (course_code IS NOT NULL OR pending_course_id IS NOT NULL);
CREATE INDEX IF NOT EXISTS survey_pending_professors_key ON public.survey_pending_professors (name_key);
CREATE UNIQUE INDEX IF NOT EXISTS survey_pending_professors_one_pending ON public.survey_pending_professors (name_key)
    WHERE status = 'pending';
ALTER TABLE public.survey_pending_professors ADD CONSTRAINT check_survey_pending_professor_status
    CHECK (status IN ('pending', 'approved', 'merged', 'rejected'));
CREATE INDEX IF NOT EXISTS survey_pending_courses_code ON public.survey_pending_courses (code);
CREATE UNIQUE INDEX IF NOT EXISTS survey_pending_courses_one_pending ON public.survey_pending_courses (code)
    WHERE status = 'pending';
ALTER TABLE public.survey_pending_courses ADD CONSTRAINT check_survey_pending_course_status
    CHECK (status IN ('pending', 'approved', 'merged', 'rejected'));
```

If the three tables already exist, run just the two partial unique indexes
before deploying. They allow one pending row per name key and per course code,
and the rating route's `ON CONFLICT` needs them, so without them every rating
for a new professor or course fails. Both are rerunnable:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS survey_pending_professors_one_pending ON public.survey_pending_professors (name_key)
    WHERE status = 'pending';
CREATE UNIQUE INDEX IF NOT EXISTS survey_pending_courses_one_pending ON public.survey_pending_courses (code)
    WHERE status = 'pending';
```

The form's difficulty question added one nullable column. Run this before
deploying the backend that asks it, or every rating fails on the missing
column. Ratings from before stay NULL and don't count toward the average.
Both are rerunnable:

```sql
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS difficulty BIGINT NULL;
DO $$ BEGIN
    ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_difficulty CHECK (difficulty BETWEEN 1 AND 5);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
```

Flagging abusive raters added the `rating_flags` table. Run this as `appuser`
(or after `SET ROLE appuser`), since the table's owner otherwise lacks access
and every `/api/rate` call fails. Run it before deploying the backend that
reads it, or every rating fails on the missing table. Both are rerunnable:

```sql
CREATE TABLE IF NOT EXISTS public.rating_flags (
    kind TEXT NOT NULL,
    value_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (kind, value_hash)
);
DO $$ BEGIN
    ALTER TABLE public.rating_flags ADD CONSTRAINT check_rating_flag_kind CHECK (kind IN ('device', 'ip'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
```

To undo a wrong flag, run `DELETE FROM rating_flags WHERE kind = 'device' AND value_hash = '...'`
(or `kind = 'ip'`). The hash is the rejected rating's `device_hash` (`ip_hash` for an
IP), which `reject-rating --abuse` deletes with the row, so a reviewer should note it
from the held row before rejecting.

Auto-published comments added a third kind, `'comment'`: `reject-rating` stores the
rejected rating's `comment_hash`, so the same text sent again waits for review
instead of publishing on a Groq ALLOW. Run this before deploying the backend that
writes it, or `reject-rating` fails on a rating with a comment. It is rerunnable:

```sql
ALTER TABLE public.rating_flags DROP CONSTRAINT IF EXISTS check_rating_flag_kind;
ALTER TABLE public.rating_flags ADD CONSTRAINT check_rating_flag_kind
    CHECK (kind IN ('device', 'ip', 'comment'));
```

`COMMENT_AUTO_PUBLISH=off`, in the backend's environment and as a repository
variable for the moderate-queue workflow, stops Groq ALLOWs from publishing
without turning off `groq1`, which chat and the review agent also use.

The daily review agent added three nullable columns to each of `survey_ratings`,
`survey_pending_professors` and `survey_pending_courses`. The rate form keeps
working without them, but `review_agent.py`, `review_ratings.py list` and the
digest need them, so run this before deploying. The block is rerunnable:

```sql
ALTER TABLE public.survey_ratings
    ADD COLUMN IF NOT EXISTS agent_decision TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reason TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reviewed_at TIMESTAMPTZ NULL;
ALTER TABLE public.survey_pending_professors
    ADD COLUMN IF NOT EXISTS agent_decision TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reason TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reviewed_at TIMESTAMPTZ NULL;
ALTER TABLE public.survey_pending_courses
    ADD COLUMN IF NOT EXISTS agent_decision TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reason TEXT NULL,
    ADD COLUMN IF NOT EXISTS agent_reviewed_at TIMESTAMPTZ NULL;
DO $$ BEGIN
    ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_agent_decision
        CHECK (agent_decision IN ('approve', 'escalate', 'reject'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE public.survey_pending_professors ADD CONSTRAINT check_survey_pending_professor_agent_decision
        CHECK (agent_decision IN ('merge', 'escalate'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE public.survey_pending_courses ADD CONSTRAINT check_survey_pending_course_agent_decision
        CHECK (agent_decision IN ('merge', 'escalate'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
```

Professor nicknames added the `professor_aliases` table, which search reads and
`review_ratings.py approve-alias` writes. Run this as `appuser` (or after
`SET ROLE appuser`) before deploying the backend that reads it, and before the
release reaches `main`: the digest workflow there reads the table, and
`review_digest.py` and `review_ratings.py list` fail without it. The block is
rerunnable:

```sql
CREATE TABLE IF NOT EXISTS public.professor_aliases (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    alias_key TEXT NOT NULL,
    slug TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
DO $$ BEGIN
    ALTER TABLE public.professor_aliases ADD CONSTRAINT professor_aliases_key_slug UNIQUE (alias_key, slug);
EXCEPTION WHEN duplicate_object OR duplicate_table THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE public.professor_aliases ADD CONSTRAINT check_professor_alias_source
        CHECK (source IN ('comment', 'merge', 'manual'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE public.professor_aliases ADD CONSTRAINT check_professor_alias_status
        CHECK (status IN ('pending', 'approved', 'rejected'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
```

Student comments wait for a reviewer before they show (`review_ratings.py
approve-comment`), while the rating itself counts as soon as it is accepted.
That added one nullable column: `pending` or `approved` when the rating has a
comment, NULL when it has none. Run this before deploying the backend that
reads it, or saving a rating fails on the missing column and the professor page
loses its review cards (it keeps the last pipeline run's numbers). Comments
saved before it start as pending, since no one has read them. All three are
rerunnable; the UPDATE runs again after the deploy (below):

```sql
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_status TEXT NULL;
DO $$ BEGIN
    ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_comment_status
        CHECK (comment_status IN ('pending', 'approved'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
UPDATE public.survey_ratings SET comment_status = 'pending'
    WHERE comment IS NOT NULL AND comment_status IS NULL;
```

Comments are then checked by a model (Groq's gpt-oss-safeguard when
the `groq1` key is set, else OpenAI). A Groq ALLOW publishes the comment;
anything else, including an OpenAI allow, waits for `review_ratings.py
approve-comment`. `backend/moderate_queue.py` retries the ones the submit
couldn't check. That
added five nullable columns, all NULL when the rating has no comment, and the
`moderation_calls` table the per-sender budgets count. Run this after the block
above and before deploying the backend that writes them, or every rating fails
on the missing columns. Comments saved before it start as `unchecked` with no
due time, so the retry job never picks them up; a reviewer reads them anyway.
All of it is rerunnable:

```sql
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_check TEXT NULL;
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_check_reason TEXT NULL;
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_check_attempts BIGINT NULL;
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_next_check_at TIMESTAMPTZ NULL;
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS comment_checked_at TIMESTAMPTZ NULL;
DO $$ BEGIN
    ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_comment_check
        CHECK (comment_check IN ('unchecked', 'allow', 'review'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
CREATE INDEX IF NOT EXISTS survey_ratings_check_due ON public.survey_ratings (comment_next_check_at)
    WHERE comment_check = 'unchecked' AND comment_next_check_at IS NOT NULL;
UPDATE public.survey_ratings SET comment_check = 'unchecked', comment_check_attempts = 0
    WHERE comment IS NOT NULL AND comment_check IS NULL;

CREATE TABLE IF NOT EXISTS public.moderation_calls (
    id UUID NOT NULL,
    called_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    source TEXT NOT NULL,
    outcome TEXT NOT NULL,
    device_hash TEXT NULL,
    ip_hash TEXT NULL,
    shared_network BOOLEAN NOT NULL DEFAULT false,
    CONSTRAINT moderation_calls_pkey PRIMARY KEY (id)
);
CREATE INDEX IF NOT EXISTS moderation_calls_called ON public.moderation_calls (called_at);
DO $$ BEGIN
    ALTER TABLE public.moderation_calls ADD CONSTRAINT check_moderation_call_source
        CHECK (source IN ('submit', 'queue'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE public.moderation_calls ADD CONSTRAINT check_moderation_call_outcome
        CHECK (outcome IN ('allow', 'review', 'block', 'unavailable'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
```

Once the new backend is live, run this. Until then the old backend keeps
saving comments with no `comment_status` or `comment_check`, which `list`,
`approve-comment` and the professor page never see, and keeps carrying an
approval over to edited text; so approve no comments before this. It backfills
those rows, adds the CHECK that keeps a comment and its status together, and
strips the `comment_removed` mark the old `reject-comment` and `remove-comment`
added: it held every later edit that carried a comment, and its non-NULL
`hold_reasons` kept the rating out of the weekly surge counts for good. A
rating held only for that mark stays held with no reason, for `approve-rating`.
Rerunnable:

```sql
UPDATE public.survey_ratings SET comment_status = 'pending'
    WHERE comment IS NOT NULL AND comment_status IS NULL;
UPDATE public.survey_ratings SET comment_check = 'unchecked', comment_check_attempts = 0
    WHERE comment IS NOT NULL AND comment_check IS NULL;
DO $$ BEGIN
    ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_comment_has_status
        CHECK ((comment IS NULL) = (comment_status IS NULL));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
UPDATE public.survey_ratings
    SET hold_reasons = NULLIF(array_to_string(array_remove(string_to_array(hold_reasons, ','),
                                                           'comment_removed'), ','), '')
    WHERE string_to_array(hold_reasons, ',') @> ARRAY['comment_removed'];
```

The daily review digest meters Groq usage, so the checker's token count is kept
on each `moderation_calls` row (NULL for OpenAI calls and failures) and each
agent run writes its totals to `review_agent_runs`. It meters Resend by counting
`email_sends`, one row per email Resend accepted (the sending key can't read
Resend's usage). Run this after the blocks above and before deploying the backend
that writes `tokens`, or every checked submit fails on the missing column. Rerunnable:

```sql
ALTER TABLE public.moderation_calls ADD COLUMN IF NOT EXISTS tokens BIGINT NULL;

CREATE TABLE IF NOT EXISTS public.review_agent_runs (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    ran_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    requests BIGINT NOT NULL,
    tokens BIGINT NOT NULL,
    keys BIGINT NOT NULL,
    CONSTRAINT review_agent_runs_pkey PRIMARY KEY (id)
);
CREATE INDEX IF NOT EXISTS review_agent_runs_ran_at ON public.review_agent_runs (ran_at);

CREATE TABLE IF NOT EXISTS public.email_sends (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT email_sends_pkey PRIMARY KEY (id)
);
CREATE INDEX IF NOT EXISTS email_sends_sent_at ON public.email_sends (sent_at);
```

The digest counts rate-form submits that failed, by reason and hour, in
`rating_failures` (no device, IP or form data). Run this before the change reaches
`main`: the backend's write is best-effort and only drops counts, but the digest
reads the table and fails without it, so no email goes out. Rerunnable:

```sql
CREATE TABLE IF NOT EXISTS public.rating_failures (
    hour TIMESTAMPTZ NOT NULL,
    reason TEXT NOT NULL,
    n BIGINT NOT NULL,
    CONSTRAINT rating_failures_pkey PRIMARY KEY (hour, reason)
);
```

Ratings require a Husky sign-in, and each new rating stores a keyed hash of the
Google account id in `survey_ratings.account_hash`. Old rows keep a NULL
`account_hash` and stay under the one-per-device index; signed-in ratings use the
one-per-account index. Run it in two steps, both rerunnable.

Step 1, before deploying the backend that writes `account_hash` (that backend must
not ship before this, or every submit fails on the missing column). The old backend
is unaffected:

```sql
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS account_hash TEXT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS survey_ratings_one_per_account ON public.survey_ratings
    (account_hash, professor_slug, pending_professor_id, course_code, pending_course_id) NULLS NOT DISTINCT
    WHERE account_hash IS NOT NULL;
```

Step 2, after the new backend is live. Until then, a signed-in rating for a device
and pair that already has an anonymous row fails on the still-full device index.
Don't run it before the deploy: the old backend's upsert can't use a partial index,
so every submit would fail. After this step a device can hold an anonymous row and
a signed-in row (or rows from two accounts) for the same pair, so restoring the full
device index can fail on duplicates. Fix forward rather than roll back.

```sql
DROP INDEX IF EXISTS public.survey_ratings_one_per_device;
CREATE UNIQUE INDEX IF NOT EXISTS survey_ratings_one_per_device ON public.survey_ratings
    (device_hash, professor_slug, pending_professor_id, course_code, pending_course_id) NULLS NOT DISTINCT
    WHERE account_hash IS NULL;
```

An Account Deletion request's `python rag/clear_ask_strikes.py --delete-account <sub>`
(run from `backend/`) deletes the account's signed-in ratings along with its Ask
history, bookmarks, student profile and page views; it reads `RATING_SECRET` from
`backend/.env` and stops before deleting anything without it. It bumps `data_version`, so professor pages drop the
ratings within a minute; cards, course pages and leaderboards follow on the next
pipeline run. A pending professor or course only those ratings named stays in the
review queue with 0 ratings; it holds the name typed into the form, not the account.
To delete only the ratings by hand, compute the hash
from their Google `sub` with the backend's `rating_identity.keyed_hash`. Run this from
`backend/` with `RATING_SECRET` already in the environment, so the secret is never
printed:

```bash
python -c "import os, rating_identity as r; print(r.keyed_hash(os.environ['RATING_SECRET'], 'account', '<sub>'))"
```

```sql
DELETE FROM public.survey_ratings WHERE account_hash = '<the printed hash>';
```

`account_hash` is keyed with `RATING_SECRET`, so changing that secret cuts every
signed-in rating off from its account: the old rows stop showing as "Already
rated", the same account can rate each pair again (one-per-account no longer
holds across the change), and a purge by `sub` no longer finds them. Device, IP and
review hashes are keyed with it too. Rotate it only after a leak, and expect the
old ratings to behave like anonymous ones afterwards.

### Student profiles and page views

Run this before merging the backend that reads these tables to dev. The rate route's
insert names `rater_level` and `rater_grad_year`, and the views route's insert names
`viewer_hash`, so that backend fails every submit and every view without them. Run it
after the account-hash steps above. It is rerunnable, and it brings a database that
already ran an earlier version of this section up to date. The
`survey_ratings` change needs a brief table lock, so it sets a 5 second lock timeout:
if it times out, rerun it.

```sql
CREATE TABLE IF NOT EXISTS public.student_profiles (
    viewer_hash TEXT NOT NULL,
    level TEXT NULL,
    grad_year SMALLINT NULL,
    majors TEXT[] NOT NULL,
    minors TEXT[] NOT NULL DEFAULT '{}',
    tracking_opt_out BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT student_profiles_pkey PRIMARY KEY (viewer_hash),
    CONSTRAINT student_profiles_majors_need_year
        CHECK (grad_year IS NULL OR cardinality(majors) > 0),
    CONSTRAINT student_profiles_check_level CHECK (level IN ('undergrad', 'grad')),
    CONSTRAINT student_profiles_level_matches_year
        CHECK (COALESCE(level = 'undergrad', false) = (grad_year IS NOT NULL)),
    CONSTRAINT student_profiles_level_needs_opt_out CHECK (level IS NOT NULL OR tracking_opt_out)
);

-- An earlier version of this section keyed student_profiles by the raw account id in
-- user_sub. The feature was unreleased, so the table should be empty and the column is just
-- renamed; rows would hold raw ids and have to be deleted, not renamed, so this refuses.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = 'student_profiles' AND column_name = 'user_sub') THEN
        IF EXISTS (SELECT 1 FROM public.student_profiles) THEN
            RAISE EXCEPTION 'student_profiles still has rows keyed by raw user_sub values: delete them first';
        END IF;
        ALTER TABLE public.student_profiles RENAME COLUMN user_sub TO viewer_hash;
    END IF;
END $$;

ALTER TABLE public.student_profiles ADD COLUMN IF NOT EXISTS level TEXT NULL;
UPDATE public.student_profiles SET level = CASE WHEN grad_year IS NOT NULL THEN 'undergrad'
    WHEN NOT tracking_opt_out THEN 'grad' END WHERE level IS NULL;
ALTER TABLE public.student_profiles DROP CONSTRAINT IF EXISTS student_profiles_check_level;
ALTER TABLE public.student_profiles ADD CONSTRAINT student_profiles_check_level
    CHECK (level IN ('undergrad', 'grad'));
ALTER TABLE public.student_profiles DROP CONSTRAINT IF EXISTS student_profiles_level_matches_year;
ALTER TABLE public.student_profiles ADD CONSTRAINT student_profiles_level_matches_year
    CHECK (COALESCE(level = 'undergrad', false) = (grad_year IS NOT NULL));
ALTER TABLE public.student_profiles DROP CONSTRAINT IF EXISTS student_profiles_level_needs_opt_out;
ALTER TABLE public.student_profiles ADD CONSTRAINT student_profiles_level_needs_opt_out
    CHECK (level IS NOT NULL OR tracking_opt_out);

CREATE TABLE IF NOT EXISTS public.page_views (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY,
    viewer_hash TEXT NOT NULL,
    item_type TEXT NOT NULL,
    item_key TEXT NOT NULL,
    viewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    visible_seconds INT NOT NULL,
    reached_section BOOLEAN NOT NULL,
    course_filter TEXT NULL,
    CONSTRAINT page_views_pkey PRIMARY KEY (id),
    CONSTRAINT page_views_check_item_type CHECK (item_type IN ('professor', 'course'))
);

-- An earlier version of this section stored the raw account id in user_sub. That table
-- was empty when this change shipped, so the column is just renamed; the rows would
-- hold raw ids and have to be deleted, not renamed, if it had any.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = 'page_views' AND column_name = 'user_sub') THEN
        IF EXISTS (SELECT 1 FROM public.page_views) THEN
            RAISE EXCEPTION 'page_views still has rows with raw user_sub values: delete them first';
        END IF;
        ALTER TABLE public.page_views RENAME COLUMN user_sub TO viewer_hash;
    END IF;
END $$;

DROP INDEX IF EXISTS public.idx_page_views_user;
CREATE INDEX IF NOT EXISTS idx_page_views_viewer ON public.page_views (viewer_hash, viewed_at);
CREATE INDEX IF NOT EXISTS idx_page_views_viewed_at ON public.page_views (viewed_at);
CREATE INDEX IF NOT EXISTS idx_page_views_item ON public.page_views (item_type, item_key);

SET lock_timeout = '5s';
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS rater_level TEXT NULL;
ALTER TABLE public.survey_ratings ADD COLUMN IF NOT EXISTS rater_grad_year SMALLINT NULL;
ALTER TABLE public.survey_ratings DROP CONSTRAINT IF EXISTS check_survey_rater_level;
-- NOT VALID skips the scan under ACCESS EXCLUSIVE; VALIDATE scans holding a lock reads and writes don't wait on.
ALTER TABLE public.survey_ratings ADD CONSTRAINT check_survey_rater_level
    CHECK (rater_level IN ('undergrad', 'grad')) NOT VALID;
ALTER TABLE public.survey_ratings VALIDATE CONSTRAINT check_survey_rater_level;
```

A Data Collection Opt-out Request's `python rag/clear_ask_strikes.py --opt-out <sub>`
(run from `backend/`; add `--dry-run` to preview) sets `tracking_opt_out` on the
account's profile and deletes its page views. It needs `RATING_SECRET` in `backend/.env`
(profiles and page views are stored under a keyed hash of the account id, `viewer_hash`, never the raw
id) and exits before touching anything without it. An account that never finished the
profile popup gets an empty opted-out row, so the opt-out still holds. New ratings stop
getting `rater_level` and `rater_grad_year`; the profile answers and the level and year
already on existing ratings stay. The empty row has no `level`, which only an opted-out
row may lack.

Page views older than 180 days (`PAGE_VIEW_RETENTION_DAYS` in `server.py`) are deleted in
batches by the same hourly job that clears account ids from `ask_log`.

### Moderation verdicts on reviews and Reddit comments

`moderation.sql_filter` hides a review or Reddit comment by its `mod_action` and
`mod_checked_at`, and Ask's evidence search checks the same columns on the row each
quote came from. They used to exist only where `backend/moderate_backfill.py` had
added them, so turning on `MODERATION_ENFORCE` against a database built from these
files failed every professor page, keyword search and Ask question. `02_tables.sql`
and `03_constraints.sql` now declare them. A database loaded before this needs the
following before `MODERATION_ENFORCE` is turned on. It is rerunnable, and it matches
what the backfill script adds:

```sql
ALTER TABLE public.rmp_reviews
    ADD COLUMN IF NOT EXISTS mod_action TEXT,
    ADD COLUMN IF NOT EXISTS mod_reason TEXT,
    ADD COLUMN IF NOT EXISTS mod_checked_at TIMESTAMPTZ;
ALTER TABLE public.reddit_text
    ADD COLUMN IF NOT EXISTS mod_action TEXT,
    ADD COLUMN IF NOT EXISTS mod_reason TEXT,
    ADD COLUMN IF NOT EXISTS mod_checked_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_rmp_reviews_mod_action
    ON public.rmp_reviews (mod_action) WHERE mod_action IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_reddit_text_mod_action
    ON public.reddit_text (mod_action) WHERE mod_action IS NOT NULL;
```

With enforcement on, a row whose `mod_checked_at` is NULL is hidden, so score the
existing rows before turning it on, or every review and Reddit comment disappears.

### Moderation budget per account

The rate form's model-call budget also counts per signed-in account, so a student
who makes up a new device token for each submit can't spend the shared campus and
Relay budget alone. Submits record the account's keyed hash in
`moderation_calls.account_hash`. Run this before this change merges to `dev`, not
just before the backend deploys: the moderation-queue cron runs `dev`'s code against
production every 10 minutes. Without the column every run spends a Groq call and then
fails to log it, so the daily cap never stops it and the same comment is due again on the
next run, and every submit that reaches the model fails after the call. Adding a
nullable column with no default only needs a brief lock, so it sets a 5 second lock
timeout: if it times out, rerun it. Rerunnable:

```sql
SET lock_timeout = '5s';
ALTER TABLE public.moderation_calls ADD COLUMN IF NOT EXISTS account_hash TEXT NULL;
```

### Optional cleanup (destructive; take a backup first)

`02_tables.sql` no longer declares the old backup tables or the tables nothing
reads. Production does not need these drops to be compatible with the code; they
only remove dead tables, and they cannot be undone. After taking a backup:

```sql
DROP TABLE public.course_catalog_bak_20260803, public.professors_catalog_bak_20260803,
           public.prof_identity, public.prof_rmp_summary, public.prof_rmp_link,
           public.rating_meta;
```
