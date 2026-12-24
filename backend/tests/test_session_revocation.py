"""Sign-out revokes the account's earlier session tokens (session_revocation.py)."""

import datetime
import threading

import jwt
import pytest

import server
from session_revocation import KEEP_DAYS, PURGE_SQL, SessionRevocations


def _rows(*pairs):
    return lambda sql, params=None: [{"user_sub": s, "revoked_before": t} for s, t in pairs]


def _boom(sql, params=None):
    raise RuntimeError('relation "session_revocations" does not exist')


def test_a_token_issued_before_the_sign_out_is_revoked_and_a_later_one_is_not():
    r = SessionRevocations()
    load = _rows(("u1", 1000))
    assert r.is_revoked({"sub": "u1", "iat": 999}, load, now=0)
    assert not r.is_revoked({"sub": "u1", "iat": 1000}, load, now=1)
    assert not r.is_revoked({"sub": "u1", "iat": 5000}, load, now=2)


def test_other_accounts_are_untouched():
    r = SessionRevocations()
    assert not r.is_revoked({"sub": "someone-else", "iat": 1}, _rows(("u1", 1000)), now=0)


def test_a_token_with_no_iat_counts_as_issued_at_time_zero():
    r = SessionRevocations()
    load = _rows(("u1", 1000))
    assert r.is_revoked({"sub": "u1"}, load, now=0)
    assert r.is_revoked({"sub": "u1", "iat": "yesterday"}, load, now=0)
    assert r.is_revoked({"sub": "u1", "iat": True}, load, now=0)


def test_an_account_that_never_signed_out_is_never_revoked():
    assert not SessionRevocations().is_revoked({"sub": "u1"}, _rows(), now=0)


def test_the_table_is_read_once_per_interval_not_per_request():
    r = SessionRevocations(refresh_seconds=30)
    reads = []
    def load(sql, params=None):
        reads.append(1)
        return []
    for t in range(0, 30, 5):
        r.is_revoked({"sub": "u1", "iat": 1}, load, now=t)
    assert len(reads) == 1
    r.is_revoked({"sub": "u1", "iat": 1}, load, now=30)
    assert len(reads) == 2


def test_a_revocation_made_by_another_worker_shows_up_at_the_next_refresh():
    r = SessionRevocations(refresh_seconds=30)
    assert not r.is_revoked({"sub": "u1", "iat": 5}, _rows(), now=0)
    assert not r.is_revoked({"sub": "u1", "iat": 5}, _rows(("u1", 100)), now=10)   # not yet reread
    assert r.is_revoked({"sub": "u1", "iat": 5}, _rows(("u1", 100)), now=31)


def test_a_failed_read_keeps_the_last_map_and_does_not_retry_every_request(capsys):
    r = SessionRevocations(refresh_seconds=30)
    assert r.is_revoked({"sub": "u1", "iat": 1}, _rows(("u1", 1000)), now=0)
    reads = []
    def failing(sql, params=None):
        reads.append(1)
        raise RuntimeError("db down")
    for t in (31, 32, 33):
        assert r.is_revoked({"sub": "u1", "iat": 1}, failing, now=t)   # still revoked from the old map
    assert len(reads) == 1
    assert "could not read session_revocations" in capsys.readouterr().out


def test_a_missing_table_leaves_sign_in_working():
    r = SessionRevocations()
    assert not r.is_revoked({"sub": "u1", "iat": 1}, _boom, now=0)


def test_revoke_covers_a_token_minted_this_very_second_and_records_the_cutoff():
    r = SessionRevocations()
    written = []
    assert r.revoke("u1", lambda sql, params: written.append(params), now=1000.4) is True
    assert written == [("u1", 1001)]
    assert r.is_revoked({"sub": "u1", "iat": 1000}, _rows(), now=1000.5)
    assert not r.is_revoked({"sub": "u1", "iat": 1001}, _rows(), now=1000.5)


def test_a_sign_out_is_not_lost_when_the_next_read_does_not_have_the_row_yet():
    r = SessionRevocations(refresh_seconds=30)
    r.is_revoked({"sub": "x"}, _rows(), now=0)
    r.revoke("u1", lambda sql, params: None, now=10)
    assert r.is_revoked({"sub": "u1", "iat": 5}, _rows(), now=40)    # reread, row not visible yet


def test_a_failed_write_still_revokes_here_and_says_so():
    r = SessionRevocations()
    assert r.revoke("u1", _boom, now=500) is False
    assert r.is_revoked({"sub": "u1", "iat": 400}, _rows(), now=501)


def test_a_failed_write_is_tried_again_at_the_next_read():
    r = SessionRevocations(refresh_seconds=30)
    written = []
    write = lambda sql, params: written.append(params)
    r.is_revoked({"sub": "x"}, _rows(), write, now=0)
    assert r.revoke("u1", _boom, now=10) is False
    r.is_revoked({"sub": "x"}, _rows(), write, now=31)
    assert written == [("u1", 11)]
    r.is_revoked({"sub": "x"}, _rows(), write, now=62)   # taken: not written a second time
    assert written == [("u1", 11)]


def test_requests_wait_for_the_first_read_instead_of_checking_an_empty_map():
    r = SessionRevocations()
    started, release = threading.Event(), threading.Event()

    def slow(sql, params=None):
        started.set()
        assert release.wait(5)
        return [{"user_sub": "u1", "revoked_before": 1000}]

    results = []
    check = lambda: results.append(r.is_revoked({"sub": "u1", "iat": 1}, slow, now=0))
    threads = [threading.Thread(target=check) for _ in range(4)]
    threads[0].start()
    assert started.wait(5)
    for t in threads[1:]:
        t.start()
    threads[1].join(0.2)
    assert results == []        # nobody got an answer while the read was still running
    release.set()
    for t in threads:
        t.join(5)
    assert results == [True] * 4


def test_a_failed_first_read_is_retried_after_seconds_not_the_full_interval():
    r = SessionRevocations(refresh_seconds=30)
    assert not r.is_revoked({"sub": "u1", "iat": 1}, _boom, now=0)
    load = _rows(("u1", 1000))
    assert not r.is_revoked({"sub": "u1", "iat": 1}, load, now=1)
    assert r.is_revoked({"sub": "u1", "iat": 1}, load, now=2)


def test_later_reads_are_handed_off_so_no_request_waits_on_them():
    jobs, reads = [], []
    r = SessionRevocations(refresh_seconds=30, run_later=jobs.append)

    def load(sql, params=None):
        reads.append(1)
        return []

    r.is_revoked({"sub": "u1"}, load, now=0)
    assert len(reads) == 1 and not jobs     # the first is waited for
    r.is_revoked({"sub": "u1"}, load, now=31)
    r.is_revoked({"sub": "u1"}, load, now=62)   # one re-read at a time
    assert len(reads) == 1 and len(jobs) == 1
    jobs.pop()()
    assert len(reads) == 2


def test_the_purge_deletes_only_what_no_live_token_can_match():
    written = []
    server.delete_old_session_revocations(lambda sql, params: written.append((sql, params)))
    assert written == [(PURGE_SQL, (KEEP_DAYS,))]


# ── through the server ───────────────────────────────────────────────────────

def _token(sub="u1", iat=None):
    claims = {"sub": sub, "email": "t@husky.neu.edu", "name": "T", "iss": server.JWT_ISSUER,
              "aud": server.JWT_AUDIENCE,
              "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)}
    if iat is not None:
        claims["iat"] = iat
    return jwt.encode(claims, server.JWT_SECRET, algorithm="HS256")


@pytest.fixture
def fresh(monkeypatch):
    """The server with an empty revocation table and a write that records into it."""
    table = {}
    monkeypatch.setattr(server, "_revocations", SessionRevocations(refresh_seconds=0))
    monkeypatch.setattr(server, "query", lambda sql, params=None: [
        {"user_sub": s, "revoked_before": t} for s, t in table.items()])
    monkeypatch.setattr(server, "_write", lambda sql, params=None: table.__setitem__(params[0], params[1]))
    server.limiter.reset()
    yield table
    server.limiter.reset()


def test_new_session_tokens_carry_an_issue_time():
    claims = server.decode_session_token(server._session_token("u1", "t@husky.neu.edu", "T", ""))
    assert abs(claims["iat"] - datetime.datetime.now().timestamp()) < 5


def test_logging_out_kills_the_token_that_was_used_to_do_it(fresh):
    client = server.app.test_client()
    token = _token(iat=int(datetime.datetime.now().timestamp()) - 60)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/me", headers=auth).status_code == 200
    resp = client.post("/api/auth/logout", headers=auth)
    assert resp.status_code == 200 and resp.get_json() == {"ok": True, "revoked": True}
    assert client.get("/api/auth/me", headers=auth).status_code == 401
    assert client.get("/api/bookmarks", headers=auth).status_code == 401


def test_logging_out_revokes_the_accounts_other_devices_too_but_not_other_accounts(fresh):
    client = server.app.test_client()
    now = int(datetime.datetime.now().timestamp())
    phone, laptop, other = _token(iat=now - 300), _token(iat=now - 100), _token("u2", now - 100)
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {phone}"})
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {laptop}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 200


def test_a_sign_in_after_the_sign_out_works(fresh):
    client = server.app.test_client()
    now = int(datetime.datetime.now().timestamp())
    fresh["u1"] = now - 30                      # signed out half a minute ago
    before, after = _token(iat=now - 60), _token(iat=now - 5)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {before}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {after}"}).status_code == 200


def test_logging_out_without_a_live_token_is_still_a_success_that_revokes_nothing(fresh):
    client = server.app.test_client()
    for headers in ({}, {"Authorization": "Bearer not.a.jwt"}):
        resp = client.post("/api/auth/logout", headers=headers)
        assert resp.status_code == 200 and resp.get_json() == {"ok": True, "revoked": False}
    assert fresh == {}


def test_a_database_failure_at_logout_is_reported_not_hidden(monkeypatch, fresh):
    def failing(sql, params=None):
        raise RuntimeError("db down")
    monkeypatch.setattr(server, "_write", failing)
    client = server.app.test_client()
    token = _token(iat=int(datetime.datetime.now().timestamp()) - 60)
    resp = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200 and resp.get_json() == {"ok": True, "revoked": False}
