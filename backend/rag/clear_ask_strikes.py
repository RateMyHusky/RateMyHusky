"""
One-off ops script: inspect and clear ask_log abuse strikes.

WHY: the abuse ladder (chat_abuse.py) treats classifier fail-closed results and
false-positives as 'strikes'. Accumulated strikes cap/ban an account on the daily
question limit even when no real question ever went through. This script lets you
see the strike rows per account and clear them for a specific account.

Reads ORACLE_DATABASE_URL from backend/.env and wraps connect() in a DNS-retry
loop. Never prints the connection string.

USAGE (from backend/):
  python rag/clear_ask_strikes.py --show                       # list strikes per account
  python rag/clear_ask_strikes.py --show --account <sub>       # detail for one account
  python rag/clear_ask_strikes.py --clear  --account <sub>     # delete that account's strike rows
  python rag/clear_ask_strikes.py --clear  --account <sub> --dry-run
  python rag/clear_ask_strikes.py --delete-data <sub>          # data deletion: Ask standing (ban) stays
  python rag/clear_ask_strikes.py --delete-account <sub>       # account deletion: everything, ban included
  python rag/clear_ask_strikes.py --delete-data <sub> --dry-run
  python rag/clear_ask_strikes.py --opt-out <sub>              # stop tracking one account (keeps ratings)
  python rag/clear_ask_strikes.py --opt-out <sub> --dry-run

The account id (<sub>) is the JWT 'sub' (server.py:764) — the value used as session_token.
"""
import os, sys, time, argparse
from dotenv import load_dotenv
import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rag.chat_abuse import STRIKE_STATUSES, account_data_counts, delete_account_data
import rating_identity
from pipeline.read_models import DATA_VERSION_SQL

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
URL = os.getenv("ORACLE_DATABASE_URL")
if not URL:
    sys.exit("Need ORACLE_DATABASE_URL in backend/.env")


def connect(attempts=20):
    last = None
    for i in range(1, attempts + 1):
        try:
            return psycopg2.connect(URL, sslmode="require", options="-c timezone=UTC")
        except psycopg2.OperationalError as e:
            if "could not translate host name" not in str(e):
                raise
            last = str(e)
            print(f"  DNS lookup flaked; retrying ({i}/{attempts})...")
            time.sleep(3)
    sys.exit(f"Could not resolve the database host after {attempts} attempts.\n{last}")


def show(cur, account=None):
    if account:
        cur.execute(
            "SELECT result_status, count(*) AS c, min(created_at) AS first, max(created_at) AS last "
            "FROM ask_log WHERE session_token = %s AND result_status = ANY(%s) "
            "GROUP BY result_status ORDER BY c DESC",
            (account, list(STRIKE_STATUSES)))
        rows = cur.fetchall()
        total = sum(r[1] for r in rows)
        print(f"\nAccount {account!r}: {total} strike(s) "
              f"({'BANNED' if total >= 6 else 'CAPPED' if total >= 3 else 'clear'})")
        for status, c, first, last in rows:
            print(f"  {status:20} {c:4}   first={first}  last={last}")
        # also show today's question count (what the daily cap measures against)
        cur.execute(
            "SELECT count(*) FROM ask_log WHERE session_token = %s AND mode = 'question' "
            "AND date_trunc('day', created_at) = current_date", (account,))
        print(f"  questions logged today: {cur.fetchone()[0]}")
        return

    cur.execute(
        "SELECT session_token, count(*) AS c FROM ask_log WHERE result_status = ANY(%s) "
        "GROUP BY session_token ORDER BY c DESC LIMIT 50",
        (list(STRIKE_STATUSES),))
    print("\n=== strikes per account (top 50; >=3 capped, >=6 banned) ===")
    for tok, c in cur.fetchall():
        flag = "BANNED" if c >= 6 else "CAPPED" if c >= 3 else ""
        print(f"  {tok!r:42} {c:4}  {flag}")


def clear(conn, cur, account, dry_run):
    cur.execute(
        "SELECT count(*) FROM ask_log WHERE session_token = %s AND result_status = ANY(%s)",
        (account, list(STRIKE_STATUSES)))
    n = cur.fetchone()[0]
    if dry_run:
        print(f"[dry-run] would delete {n} strike row(s) for {account!r}")
        return
    cur.execute(
        "DELETE FROM ask_log WHERE session_token = %s AND result_status = ANY(%s)",
        (account, list(STRIKE_STATUSES)))
    conn.commit()
    print(f"Deleted {cur.rowcount} strike row(s) for {account!r}. Account is now clear.")


def purge_account_data(conn, cur, account, dry_run, rating_secret, keep_standing=False):
    """Counts (and, unless dry_run, deletes and commits) everything one account has, for
    both the CLI and the admin app. Returns {"ask_log", "kept_strikes", "bookmarks",
    "ratings", "profiles", "page_views", "moderation_calls", "opt_out_kept"}: rows deleted,
    or rows that would be (moderation_calls rows are kept, with the account hash set to NULL). Raises ValueError without RATING_SECRET before touching anything: ratings and page
    views are found by keyed hash, so a purge without it would be half-done.

    keep_standing=True is a data deletion: the strikes that still count are kept with their
    text removed (chat_abuse.delete_account_data), so an Ask warning, cap or ban survives.
    False is an account deletion: every row goes, any ban included.

    A profile row that had tracking_opt_out is replaced by the opted-out stub (the same
    row opt_out inserts), so erasing an account doesn't undo its opt-out and ask it again.
    Bumps data_version, so cached professor pages drop the account's ratings and comments
    within a minute."""
    if not rating_secret:
        raise ValueError("Need RATING_SECRET in backend/.env to find the account's ratings")
    account_hash = rating_identity.keyed_hash(rating_secret, "account", account)
    viewer_hash = rating_identity.keyed_hash(rating_secret, "viewer", account)
    if dry_run:
        c = account_data_counts(cur, account)
        kept = c["live_strikes"] if keep_standing else 0
        counts = {"ask_log": c["ask_rows"] - kept, "kept_strikes": kept, "bookmarks": c["bookmarks"]}
        for key, sql, param in (
                ("ratings", "SELECT count(*) FROM survey_ratings WHERE account_hash = %s", account_hash),
                ("profiles", "SELECT count(*) FROM student_profiles WHERE viewer_hash = %s", viewer_hash),
                ("page_views", "SELECT count(*) FROM page_views WHERE viewer_hash = %s", viewer_hash),
                ("moderation_calls", "SELECT count(*) FROM moderation_calls WHERE account_hash = %s",
                 account_hash)):
            cur.execute(sql, (param,))
            counts[key] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM student_profiles WHERE viewer_hash = %s AND tracking_opt_out", (viewer_hash,))
        counts["opt_out_kept"] = cur.fetchone()[0] > 0
        return counts
    r = delete_account_data(cur, account, keep_standing)
    counts = {"ask_log": r["deleted"], "kept_strikes": r["kept_strikes"], "bookmarks": r["bookmarks_deleted"]}
    cur.execute("DELETE FROM survey_ratings WHERE account_hash = %s", (account_hash,))
    counts["ratings"] = cur.rowcount
    # The model-call log has no other link to the account, so only its hash is cleared.
    cur.execute("UPDATE moderation_calls SET account_hash = NULL WHERE account_hash = %s", (account_hash,))
    counts["moderation_calls"] = cur.rowcount
    cur.execute("DELETE FROM student_profiles WHERE viewer_hash = %s RETURNING tracking_opt_out", (viewer_hash,))
    profile = cur.fetchall()
    counts["profiles"] = len(profile)
    counts["opt_out_kept"] = any(row[0] for row in profile)
    if counts["opt_out_kept"]:
        cur.execute("INSERT INTO student_profiles (viewer_hash, majors, tracking_opt_out) VALUES (%s, '{}', true)",
                    (viewer_hash,))
    cur.execute("DELETE FROM page_views WHERE viewer_hash = %s", (viewer_hash,))
    counts["page_views"] = cur.rowcount
    cur.execute(DATA_VERSION_SQL)
    conn.commit()
    return counts


def purge_account(conn, cur, account, dry_run, rating_secret, keep_standing=False):
    """Data-erasure CLI: delete one account's Ask rows (query text, answer_text, ip_hash),
    bookmarks, the ratings it submitted while signed in, its student profile, its page
    views and its account ID in the model-call log (see purge_account_data). keep_standing=True (--delete-data) keeps the live
    strikes without their text so an Ask ban survives; False (--delete-account) removes
    them too. Without RATING_SECRET it exits before touching anything, dry run included."""
    try:
        c = purge_account_data(conn, cur, account, dry_run, rating_secret, keep_standing)
    except ValueError as e:
        sys.exit(str(e))
    kept = "; the profile is replaced by an opted-out row, so the opt-out still holds" if c["opt_out_kept"] else ""
    rows = (f"{c['ask_log']} ask_log row(s), {c['bookmarks']} bookmark row(s), "
            f"{c['ratings']} rating row(s), {c['profiles']} student profile row(s) and "
            f"{c['page_views']} page view row(s) for {account!r}, and clears the account ID from "
            f"{c['moderation_calls']} model-call log row(s)")
    if keep_standing:
        strikes = (f" Kept {c['kept_strikes']} live strike(s) without their text: Ask standing unchanged."
                   if c["kept_strikes"] else "")
    else:
        strikes = " Account removed, strikes and any ban included."
    if dry_run:
        print(f"[dry-run] would delete {rows}{kept}.{strikes}")
        return
    print(f"Deleted {rows}{kept}.{strikes} "
          "Ratings from before sign-in was required are matched by device ID by hand.")


def opt_out(conn, cur, account, dry_run, rating_secret):
    """Stop tracking one account: set tracking_opt_out and delete its page views. New
    ratings stop getting rater_level and rater_grad_year; profile answers and the level
    and year already on existing ratings stay. An account with no profile gets a stub row
    (empty majors, no level, no grad year; only an opted-out row may lack a level) so the opt-out still holds if it never finished the popup.

    The flag is set first and the views deleted after, in one transaction: record_view's
    INSERT locks the profile row FOR SHARE, so a view in flight either lands before the
    upsert (and is deleted here) or finds the flag set and inserts nothing. Views are found
    by keyed hash, so without RATING_SECRET it exits before touching anything, dry run
    included."""
    if not rating_secret:
        sys.exit("Need RATING_SECRET in backend/.env to find the account's page views")
    viewer_hash = rating_identity.keyed_hash(rating_secret, "viewer", account)
    cur.execute("SELECT count(*) FROM page_views WHERE viewer_hash = %s", (viewer_hash,))
    nv = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM student_profiles WHERE viewer_hash = %s", (viewer_hash,))
    has_profile = cur.fetchone()[0] > 0
    profile_note = "existing profile" if has_profile else "no profile: will create an opted-out row"
    if dry_run:
        print(f"[dry-run] would opt {account!r} out of tracking and delete {nv} page view row(s) "
              f"({profile_note})")
        return
    cur.execute(
        "INSERT INTO student_profiles (viewer_hash, majors, tracking_opt_out) VALUES (%s, '{}', true) "
        "ON CONFLICT (viewer_hash) DO UPDATE SET tracking_opt_out = true, updated_at = now()",
        (viewer_hash,))
    cur.execute("DELETE FROM page_views WHERE viewer_hash = %s", (viewer_hash,))
    nv_deleted = cur.rowcount
    conn.commit()
    profile_note = "existing profile" if has_profile else "no profile: created an opted-out row"
    print(f"Opted {account!r} out of tracking and deleted {nv_deleted} page view row(s) "
          f"({profile_note}). Profile answers and existing ratings are unchanged.")


def main():
    p = argparse.ArgumentParser(description="Inspect/clear ask_log abuse strikes or purge an account.")
    p.add_argument("--show", action="store_true")
    p.add_argument("--clear", action="store_true")
    p.add_argument("--delete-data", metavar="SUB",
                   help="data deletion: delete the account's questions, bookmarks, signed-in ratings, "
                        "student profile and page views, but keep its Ask standing")
    p.add_argument("--delete-account", metavar="SUB",
                   help="account deletion: everything --delete-data removes, plus its strikes and any ban")
    p.add_argument("--opt-out", metavar="SUB",
                   help="opt this account out of tracking: set the flag and delete its page views")
    p.add_argument("--account", help="JWT sub / session_token of the account")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    if not (args.show or args.clear or args.delete_data or args.delete_account or args.opt_out):
        p.error("pass --show, --clear, --delete-data, --delete-account or --opt-out")
    if args.clear and not args.account:
        p.error("--clear requires --account")

    conn = connect()
    cur = conn.cursor()
    if args.show:
        show(cur, args.account)
    if args.clear:
        clear(conn, cur, args.account, args.dry_run)
    secret = os.getenv("RATING_SECRET")
    if args.delete_data:
        purge_account(conn, cur, args.delete_data, args.dry_run, secret, keep_standing=True)
    if args.delete_account:
        purge_account(conn, cur, args.delete_account, args.dry_run, secret, keep_standing=False)
    if args.opt_out:
        opt_out(conn, cur, args.opt_out, args.dry_run, secret)
    cur.close(); conn.close()


if __name__ == "__main__":
    main()
