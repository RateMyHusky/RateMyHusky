"""The two statements session_revocation.py runs, against the real schema."""

import time

from session_revocation import KEEP_DAYS, LOAD_SQL, PURGE_SQL, REVOKE_SQL, SessionRevocations

from .pgutil import query_fn, rows, truncate


def _write(conn):
    def write(sql, params=None):
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()
    return write


def test_a_sign_out_round_trips_through_the_table(pg):
    truncate(pg, "session_revocations")
    now = time.time()
    assert SessionRevocations().revoke("u1", _write(pg), now=now) is True
    loaded = query_fn(pg)(LOAD_SQL, (KEEP_DAYS,))
    assert [(x["user_sub"], x["revoked_before"]) for x in loaded] == [("u1", int(now) + 1)]
    # ...and a fresh process that reads it back refuses the token issued before the sign-out
    assert SessionRevocations().is_revoked({"sub": "u1", "iat": int(now)}, query_fn(pg), now=now)
    assert not SessionRevocations().is_revoked({"sub": "u1", "iat": int(now) + 1}, query_fn(pg), now=now)


def test_a_later_sign_out_moves_the_cutoff_forward_and_an_earlier_one_never_back(pg):
    truncate(pg, "session_revocations")
    write = _write(pg)
    write(REVOKE_SQL, ("u1", 1_700_000_100))
    write(REVOKE_SQL, ("u1", 1_700_000_050))
    write(REVOKE_SQL, ("u1", 1_700_000_200))
    [row] = rows(pg, "SELECT floor(extract(epoch FROM revoked_before))::bigint AS t FROM session_revocations")
    assert row["t"] == 1_700_000_200


def test_rows_older_than_any_live_token_are_not_loaded(pg):
    truncate(pg, "session_revocations")
    _write(pg)("INSERT INTO session_revocations VALUES ('old', now() - interval '30 days'), ('new', now())")
    assert [x["user_sub"] for x in query_fn(pg)(LOAD_SQL, (8,))] == ["new"]


def test_the_purge_removes_old_rows_only(pg):
    truncate(pg, "session_revocations")
    write = _write(pg)
    write("INSERT INTO session_revocations VALUES ('old', now() - interval '30 days'), ('new', now())")
    write(PURGE_SQL, (KEEP_DAYS,))
    assert [x["user_sub"] for x in rows(pg, "SELECT user_sub FROM session_revocations")] == ["new"]

