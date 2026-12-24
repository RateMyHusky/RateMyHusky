"""The admin app's Delete data / Delete account buttons must delete exactly what
clear_ask_strikes.py --delete-data / --delete-account do (all call purge_account_data).
Fake connection, no live DB."""

import importlib
import os

import pytest

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
os.environ.setdefault("JWT_SECRET", "test-secret")

import rating_identity
from tests.test_purge_bookmarks import COUNTS, SECRET, FakeConn, FakeCursor


class AdminConn(FakeConn):
    def __init__(self, cur):
        super().__init__()
        self.cur = cur

    def cursor(self, *a, **k):
        return self

    def __enter__(self):
        return self.cur

    def __exit__(self, *exc):
        return False


@pytest.fixture
def admin(monkeypatch):
    import psycopg2
    cur = FakeCursor(COUNTS, opted_out=True)
    conn = AdminConn(cur)
    monkeypatch.setattr(psycopg2, "connect", lambda *a, **k: conn)
    module = importlib.import_module("rag.ask_admin")
    monkeypatch.setattr(module, "conn", conn)
    monkeypatch.setenv("RATING_SECRET", SECRET)
    return module.app.test_client(), cur, conn


def deletes(cur):
    return {s.split()[2]: p for s, p in cur.executed if s.lower().startswith("delete")}


def test_dry_run_counts_everything_and_deletes_nothing(admin):
    client, cur, conn = admin
    got = client.post("/api/users/user-1/delete_account", json={"dry_run": True}).get_json()
    assert got == {"deleted": 3, "kept_strikes": 0, "bookmarks_deleted": 2, "ratings_deleted": 4, "profiles_deleted": 1,
                   "page_views_deleted": 9, "moderation_calls_cleared": 5, "opt_out_kept": True}
    assert deletes(cur) == {} and conn.commits == 0


def test_purge_deletes_what_the_script_does(admin):
    client, cur, conn = admin
    got = client.post("/api/users/user-1/delete_account", json={"dry_run": False}).get_json()
    assert got["deleted"] == 3 and got["bookmarks_deleted"] == 2   # keys the page already reads
    assert got["ratings_deleted"] == 4 and got["page_views_deleted"] == 9 and got["opt_out_kept"] is True
    assert deletes(cur) == {
        "ask_log": ("user-1",), "bookmarks": ("user-1",),
        "survey_ratings": (rating_identity.keyed_hash(SECRET, "account", "user-1"),),
        "student_profiles": (rating_identity.keyed_hash(SECRET, "viewer", "user-1"),),
        "page_views": (rating_identity.keyed_hash(SECRET, "viewer", "user-1"),)}
    assert any(s.startswith("INSERT INTO student_profiles") for s, _ in cur.executed)   # opted-out row put back
    assert conn.commits == 1


@pytest.mark.parametrize("dry_run", [True, False])
def test_purge_without_a_rating_secret_refuses_before_touching_anything(admin, monkeypatch, dry_run):
    client, cur, conn = admin
    monkeypatch.delenv("RATING_SECRET")
    resp = client.post("/api/users/user-1/delete_account", json={"dry_run": dry_run})
    assert resp.status_code == 500 and "RATING_SECRET" in resp.get_json()["error"]
    assert cur.executed == [] and conn.commits == 0


def test_purge_retries_once_on_a_stale_connection(admin):
    import psycopg2
    client, cur, conn = admin
    real = cur.execute

    def dropped(sql, params=None):   # the idle connection was dropped: first statement fails
        cur.execute = real
        raise psycopg2.OperationalError("server closed the connection unexpectedly")
    cur.execute = dropped
    resp = client.post("/api/users/user-1/delete_account", json={"dry_run": False})
    assert resp.status_code == 200 and resp.get_json()["page_views_deleted"] == 9
    assert conn.commits == 1


def test_delete_data_keeps_the_live_strikes(admin):
    client, cur, conn = admin
    got = client.post("/api/users/user-1/delete_data", json={"dry_run": False}).get_json()
    assert got["deleted"] == 2 and got["kept_strikes"] == 1 and got["ratings_deleted"] == 4
    assert any(s.startswith("UPDATE ask_log") for s, _ in cur.executed)
    assert conn.commits == 1
