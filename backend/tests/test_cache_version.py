import os

import psycopg2
import psycopg2.extensions
import pytest

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
import server  # noqa: E402


def test_a_new_data_version_misses_the_old_entries(monkeypatch):
    version = {"v": 1}
    monkeypatch.setattr(server, "data_version", lambda: version["v"])
    server._cache.clear()
    server.cache_set("prof_full:x", {"a": 1})
    assert server.cache_get("prof_full:x") == {"a": 1}
    version["v"] = 2
    assert server.cache_get("prof_full:x") is None


def test_data_version_is_read_at_most_once_a_minute(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "query_one", lambda sql, params=None: calls.append(sql) or {"value": 7})
    monkeypatch.setattr(server, "_version_state", {"value": 0, "checked": 0.0})
    now = {"t": 1000.0}
    monkeypatch.setattr(server.time, "time", lambda: now["t"])
    assert server.data_version() == 7
    now["t"] += 30
    assert server.data_version() == 7 and len(calls) == 1
    now["t"] += 31
    server.data_version()
    assert len(calls) == 2


def test_a_version_change_clears_the_cache(monkeypatch):
    monkeypatch.setattr(server, "_cache", {"v1:x": {"data": 1, "ts": 0}})
    monkeypatch.setattr(server, "query_one", lambda sql, params=None: {"value": 2})
    monkeypatch.setattr(server, "_version_state", {"value": 1, "checked": 1000.0})
    now = {"t": 1061.0}
    monkeypatch.setattr(server.time, "time", lambda: now["t"])
    assert server.data_version() == 2
    assert server._cache == {}


def test_a_missing_version_row_means_version_zero(monkeypatch):
    monkeypatch.setattr(server, "query_one", lambda sql, params=None: None)
    monkeypatch.setattr(server, "_version_state", {"value": 0, "checked": 0.0})
    monkeypatch.setattr(server.time, "time", lambda: 1000.0)
    assert server.data_version() == 0


def test_ttl_is_a_day():
    assert server.CACHE_TTL == 86400


def test_cache_is_bounded_and_evicts_oldest(monkeypatch):
    monkeypatch.setattr(server, "data_version", lambda: 1)
    monkeypatch.setattr(server, "CACHE_MAX_SIZE", 2)
    server._cache.clear()
    server.cache_set("a", 1)
    server.cache_set("b", 2)
    server.cache_set("c", 3)
    assert server.cache_get("a") is None
    assert server.cache_get("b") == 2 and server.cache_get("c") == 3
    assert len(server._cache) == 2
    server.cache_set("b", 22)   # re-setting moves it to newest
    server.cache_set("d", 4)
    assert server.cache_get("c") is None
    assert server.cache_get("b") == 22 and server.cache_get("d") == 4
    server._cache.clear()


def test_a_cache_hit_keeps_a_popular_entry_from_eviction(monkeypatch):
    # Junk keys minted from free-text params must not push out a page people keep reading.
    monkeypatch.setattr(server, "data_version", lambda: 1)
    monkeypatch.setattr(server, "CACHE_MAX_SIZE", 3)
    server._cache.clear()
    server.cache_set("home", "hot")
    for i in range(20):
        server.cache_set(f"junk{i}", i)
        assert server.cache_get("home") == "hot"
    assert len(server._cache) == 3
    server._cache.clear()


def test_a_cache_hit_keeps_a_popular_catalog_page_from_eviction(monkeypatch):
    # Catalog pages are capped by their own list, which a hit has to reorder too.
    monkeypatch.setattr(server, "data_version", lambda: 1)
    monkeypatch.setattr(server, "CATALOG_CACHE_MAX", 3)
    server._cache.clear()
    server._catalog_cache_keys.clear()
    home = server._CATALOG_CACHE_PREFIXES[0] + "home"
    server.cache_set(home, "hot")
    for i in range(20):
        server.cache_set(f"{server._CATALOG_CACHE_PREFIXES[0]}junk{i}", i)
        assert server.cache_get(home) == "hot"
    server._cache.clear()
    server._catalog_cache_keys.clear()


def test_a_cache_hit_does_not_renew_the_expiry(monkeypatch):
    # Otherwise a popular page would never reach the TTL and never be rebuilt.
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(server, "data_version", lambda: 1)
    monkeypatch.setattr(server.time, "time", lambda: clock["now"])
    monkeypatch.setattr(server, "_cache", {})
    monkeypatch.setattr(server, "_catalog_cache_keys", {})
    server.cache_set("popular", 1)
    clock["now"] += server.CACHE_TTL - 1
    assert server.cache_get("popular") == 1
    clock["now"] += 1
    assert server.cache_get("popular") is None


def test_a_failed_version_read_keeps_the_last_version(monkeypatch):
    def fail(sql, params=None):
        raise psycopg2.extensions.QueryCanceledError("canceling statement")

    monkeypatch.setattr(server, "query_one", fail)
    monkeypatch.setattr(server, "_version_state", {"value": 4, "checked": 1000.0})
    monkeypatch.setattr(server.time, "time", lambda: 1061.0)
    assert server.data_version() == 4


def _cancelling_conn(executed, rollback_fails=False):
    class Cur:
        def execute(self, sql, params=()):
            executed.append(sql)
            raise psycopg2.extensions.QueryCanceledError("canceling statement")

    class Conn:
        closed = 0

        def cursor(self, **kw):
            return Cur()

        def rollback(self):
            if rollback_fails:
                raise psycopg2.InterfaceError("connection already closed")
            executed.append("rollback")

    return Conn()


def test_a_cancelled_query_is_rolled_back_not_retried(monkeypatch):
    executed = []
    monkeypatch.setattr(server, "get_db", lambda: _cancelling_conn(executed))
    monkeypatch.setattr(server, "_discard_db_conn", lambda: executed.append("discard"))
    with pytest.raises(psycopg2.extensions.QueryCanceledError):
        server.query("SELECT 1")
    assert executed == ["SELECT 1", "rollback"]


def test_a_cancelled_write_is_rolled_back(monkeypatch):
    executed = []
    monkeypatch.setattr(server, "get_db", lambda: _cancelling_conn(executed))
    monkeypatch.setattr(server, "_discard_db_conn", lambda: executed.append("discard"))
    server._chat_write("INSERT 1")
    with pytest.raises(psycopg2.extensions.QueryCanceledError):
        server._write("INSERT 2")
    assert executed == ["INSERT 1", "rollback", "INSERT 2", "rollback"]


def test_a_failed_log_write_rolls_back_so_the_next_write_runs(monkeypatch):
    """A failed old-row delete must not leave the connection in an aborted transaction:
    the account-id clear that follows it in anonymize_old_ask_log runs on the same connection."""
    executed = []

    class Cur:
        def execute(self, sql, params=()):
            if conn.aborted:
                raise psycopg2.errors.InFailedSqlTransaction("current transaction is aborted")
            executed.append(sql)
            if sql.startswith("DELETE FROM ask_log"):
                conn.aborted = True
                raise psycopg2.errors.ForeignKeyViolation("violates foreign key constraint")

    class Conn:
        aborted = False

        def cursor(self, **kw):
            return Cur()

        def commit(self):
            executed.append("commit")

        def rollback(self):
            self.aborted = False
            executed.append("rollback")

    conn = Conn()
    monkeypatch.setattr(server, "get_db", lambda: conn)
    monkeypatch.setattr(server, "_ask_log_ip_cleared", {"done": False})
    server.anonymize_old_ask_log()
    assert executed[1] == "rollback" and executed[2].startswith("UPDATE ask_log SET session_token = NULL")
    assert executed[-1] == "commit" and server._ask_log_ip_cleared["done"] is True


def test_a_failed_rollback_discards_the_connection(monkeypatch):
    executed = []
    monkeypatch.setattr(server, "get_db", lambda: _cancelling_conn(executed, rollback_fails=True))
    monkeypatch.setattr(server, "_discard_db_conn", lambda: executed.append("discard"))
    with pytest.raises(psycopg2.extensions.QueryCanceledError):
        server.query("SELECT 1")
    assert executed == ["SELECT 1", "discard"]


def test_a_variant_slug_reuses_the_canonical_payload(monkeypatch):
    monkeypatch.setattr(server, "data_version", lambda: 1)
    server._cache.clear()
    builds = []

    def fake_build(slug, *args, **kwargs):
        builds.append(slug)
        return {"identity": {"slug": "jane-doe"}}

    monkeypatch.setattr(server, "build_payload", fake_build)
    monkeypatch.setattr(server, "_resolve_professor",
                        lambda slug, q: {"slug": "jane-doe"} if slug.strip().lower() == "jane-doe" else None)
    first = server.professor_payload("Jane-Doe")
    assert server.professor_payload("Jane-Doe") is first
    assert server.professor_payload("jane-doe") is first
    assert builds == ["jane-doe"]
    # the variant stores a slug, not another copy of the payload
    assert server.cache_get("prof_slug:Jane-Doe") == "jane-doe"


def test_a_new_variant_of_a_cached_page_does_not_rebuild_it(monkeypatch):
    monkeypatch.setattr(server, "data_version", lambda: 1)
    server._cache.clear()
    builds = []
    monkeypatch.setattr(server, "build_payload",
                        lambda slug, *a, **k: builds.append(slug) or {"identity": {"slug": "jane-doe"}})
    monkeypatch.setattr(server, "_resolve_professor",
                        lambda slug, q: {"slug": "jane-doe"} if slug.strip().lower() == "jane-doe" else None)
    first = server.professor_payload("jane-doe")
    for variant in ("JANE-DOE", "Jane-doe", " jane-doe"):
        assert server.professor_payload(variant) is first
    assert builds == ["jane-doe"]
    assert server.professor_payload("nobody") is None and builds == ["jane-doe"]
    server._cache.clear()
