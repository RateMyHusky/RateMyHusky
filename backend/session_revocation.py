"""Server-side sign-out for the stateless session JWTs.

A session token is valid until its `exp` and nothing on the server remembers it, so logging out
only dropped the browser's copy: a token copied out of localStorage before that kept working for
up to SESSION_DAYS. Logging out now records "everything this account was issued before now" in
session_revocations, and decode_session_token refuses any token issued before that.

Injectable like bookmarks.py: `load` and `write` are the server's query and write helpers, so
this is unit-tested without a database. The table is read into memory. Requests wait for the
first read only; after that a stale copy is re-read through `run_later` (a background thread in
the server) every REFRESH_SECONDS, and a second worker lags a revocation by about that long.
If the table can't be read (not created yet, database down) the last map stays in force:
sign-in keeps working and revocation simply doesn't apply until a read succeeds. A sign-out
whose write fails is held and written again at each re-read, by the server's hourly job, and
when the same token asks to sign out again; a restart before one succeeds still loses it.

Signing out from a tab whose token has already expired revokes nothing: an expired token
proves nothing, so it can't end the account's other sessions.
"""

import time
from threading import Lock

REFRESH_SECONDS = 30
RETRY_SECONDS = 2   # between reads until the first one succeeds: there is no old map to fall back on
# Tokens live SESSION_DAYS (7), so a revocation older than this can no longer match one.
KEEP_DAYS = 8

LOAD_SQL = ("SELECT user_sub, floor(extract(epoch FROM revoked_before))::bigint AS revoked_before "
            "FROM session_revocations WHERE revoked_before > now() - make_interval(days => %s)")
REVOKE_SQL = ("INSERT INTO session_revocations (user_sub, revoked_before) VALUES (%s, to_timestamp(%s)) "
              "ON CONFLICT (user_sub) DO UPDATE SET revoked_before = GREATEST("
              "session_revocations.revoked_before, EXCLUDED.revoked_before)")
PURGE_SQL = "DELETE FROM session_revocations WHERE revoked_before < now() - make_interval(days => %s)"


class SessionRevocations:
    def __init__(self, refresh_seconds=REFRESH_SECONDS, run_later=None):
        self._refresh_seconds = refresh_seconds
        self._run_later = run_later or (lambda job: job())
        self._before = {}       # user_sub -> epoch second; tokens issued earlier are revoked
        self._unwritten = {}    # user_sub -> cutoff the database hasn't taken yet
        self._attempted_at = None   # None until the first read has finished, either way
        self._loaded = False        # a read has succeeded
        self._refreshing = False
        self._lock = Lock()
        self._first_read = Lock()

    def _store(self, sub, cutoff, write):
        """Writes one sign-out, keeping it for a later try if that fails. Never raises."""
        try:
            write(REVOKE_SQL, (sub, cutoff))
        except Exception as e:
            print(f"[session_revocation] could not record a sign-out: {type(e).__name__}", flush=True)
            return False
        with self._lock:
            if self._unwritten.get(sub, 0) <= cutoff:
                self._unwritten.pop(sub, None)
        return True

    def write_held(self, write):
        """Tries again to write every sign-out the database hasn't taken. Never raises."""
        with self._lock:
            held = list(self._unwritten.items())
        for sub, cutoff in held:
            if not self._store(sub, cutoff, write):
                break

    def ensure_written(self, sub, write):
        """For an account already signed out here: True once the database has that sign-out,
        writing it again if an earlier write failed. The cutoff doesn't move, so a revoked
        token sent again can't end a newer session."""
        with self._lock:
            cutoff = self._unwritten.get(sub)
        return cutoff is None or self._store(sub, cutoff, write)

    def _read(self, load, write, now):
        """Writes any held sign-outs, then re-reads the table. Never raises."""
        if write is not None:
            self.write_held(write)
        try:
            rows = load(LOAD_SQL, (KEEP_DAYS,))
        except Exception as e:
            print(f"[session_revocation] could not read session_revocations: {type(e).__name__}", flush=True)
            return
        fresh = {row["user_sub"]: int(row["revoked_before"]) for row in rows}
        with self._lock:
            # Keep a revocation made here since the read started: the row it wrote may not be in
            # `rows`. One past KEEP_DAYS is dropped, as its row is: no live token can match it.
            for sub, ts in self._before.items():
                if ts >= now - KEEP_DAYS * 86400:
                    fresh[sub] = max(ts, fresh.get(sub, 0))
            self._before = fresh
            self._loaded = True

    def _refresh(self, load, write, now):
        """Re-reads the table when the held copy is stale. A failed read keeps the old map and
        waits before trying again, so a missing table costs one failed query per interval,
        not one per request."""
        if self._attempted_at is None:
            # Nothing to check against yet: everyone waits for this one read.
            with self._first_read:
                if self._attempted_at is None:
                    self._read(load, write, now)
                    self._attempted_at = now
            return
        interval = self._refresh_seconds if self._loaded else min(RETRY_SECONDS, self._refresh_seconds)
        with self._lock:
            if self._refreshing or now - self._attempted_at < interval:
                return
            self._refreshing = True
            self._attempted_at = now

        def job():
            try:
                self._read(load, write, now)
            finally:
                self._refreshing = False

        try:
            self._run_later(job)
        except Exception as e:   # no thread to be had: try again next interval
            self._refreshing = False
            print(f"[session_revocation] could not start a re-read: {type(e).__name__}", flush=True)

    def is_revoked(self, claims, load, write=None, now=None):
        """True when this token was issued before its account's latest sign-out. A token with no
        `iat` (issued before tokens carried one) counts as issued at time zero, so any sign-out
        revokes it."""
        now = time.time() if now is None else now
        self._refresh(load, write, now)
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
            self._unwritten[sub] = max(cutoff, self._unwritten.get(sub, 0))
        return self._store(sub, cutoff, write)
