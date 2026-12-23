"""The two statements session_revocation.py runs, against the real schema."""

from session_revocation import LOAD_SQL, REVOKE_SQL, SessionRevocations

from .pgutil import query_fn, rows, truncate


def _write(conn):
    def write(sql, params=None):
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()
    return write


def test_a_sign_out_round_trips_through_the_table(pg):
    truncate(pg, "session_revocations")
    r = SessionRevocations(refresh_seconds=0)
    assert r.revoke("u1", _write(pg), now=1_700_000_000.4) is True
    assert [(x["user_sub"], x["revoked_before"]) for x in query_fn(pg)(LOAD_SQL, (10_000_000,))] == [
        ("u1", 1_700_000_001)]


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
