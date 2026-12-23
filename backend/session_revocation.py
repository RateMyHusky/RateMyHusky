"""Server-side sign-out for the stateless session JWTs.

A session token is valid until its `exp` and nothing on the server remembers it, so logging out
only dropped the browser's copy: a token copied out of localStorage before that kept working for
up to SESSION_DAYS. Logging out now records "everything this account was issued before now" in
session_revocations, and decode_session_token refuses any token issued before that.

Injectable like bookmarks.py: `load` and `write` are the server's query and write helpers, so
this is unit-tested without a database. The table is read into memory and refreshed every
REFRESH_SECONDS, so no request waits on it, and a second worker lags a revocation by at most
that long. If the table can't be read (not created yet, database down) the last map stays in
force: sign-in keeps working and revocation simply doesn't apply until the read succeeds.
"""

import time
from threading import Lock

REFRESH_SECONDS = 30
# Tokens live SESSION_DAYS (7), so a revocation older than this can no longer match one.
KEEP_DAYS = 8

LOAD_SQL = ("SELECT user_sub, floor(extract(epoch FROM revoked_before))::bigint AS revoked_before "
            "FROM session_revocations WHERE revoked_before > now() - make_interval(days => %s)")
REVOKE_SQL = ("INSERT INTO session_revocations (user_sub, revoked_before) VALUES (%s, to_timestamp(%s)) "
              "ON CONFLICT (user_sub) DO UPDATE SET revoked_before = GREATEST("
              "session_revocations.revoked_before, EXCLUDED.revoked_before)")


class SessionRevocations:
    def __init__(self, refresh_seconds=REFRESH_SECONDS):
        self._refresh_seconds = refresh_seconds
        self._before = {}      # user_sub -> epoch second; tokens issued earlier are revoked
        self._loaded_at = None
        self._lock = Lock()

    def _refresh(self, load, now):
        """Re-reads the table when the held copy is stale. Never raises; a failed read keeps the
        old map and waits a full interval before trying again, so a missing table costs one
        failed query per interval, not one per request."""
        with self._lock:
            if self._loaded_at is not None and now - self._loaded_at < self._refresh_seconds:
                return
            self._loaded_at = now
        try:
            rows = load(LOAD_SQL, (KEEP_DAYS,))
        except Exception as e:
            print(f"[session_revocation] could not read session_revocations: {type(e).__name__}", flush=True)
            return
        fresh = {row["user_sub"]: int(row["revoked_before"]) for row in rows}
        with self._lock:
            # Keep a revocation made here since the read started: the row it wrote may not be in `rows`.
            for sub, ts in self._before.items():
                fresh[sub] = max(ts, fresh.get(sub, 0))
            self._before = fresh

    def is_revoked(self, claims, load, now=None):
        """True when this token was issued before its account's latest sign-out. A token with no
        `iat` (issued before tokens carried one) counts as issued at time zero, so any sign-out
        revokes it."""
        now = time.time() if now is None else now
        self._refresh(load, now)
        before = self._before.get(claims.get("sub"))
        if before is None:
            return False
        iat = claims.get("iat")
        return (iat if isinstance(iat, (int, float)) and not isinstance(iat, bool) else 0) < before

    def revoke(self, sub, write, now=None):
        """Revokes every token issued to `sub` so far; True when the database recorded it. The
        cutoff is the next whole second, so a token minted this very second is covered too
        (a sign-in completed within one second of signing out would be refused: a round trip
        through Google takes longer than that)."""
        now = time.time() if now is None else now
        cutoff = int(now) + 1
        with self._lock:
            self._before[sub] = max(cutoff, self._before.get(sub, 0))
        try:
            write(REVOKE_SQL, (sub, cutoff))
        except Exception as e:
            print(f"[session_revocation] could not record a sign-out: {type(e).__name__}", flush=True)
            return False
        return True
