"""batch_reads.fetch_all against a real server: its own statement budget, and the connection's back after."""

import psycopg2
import pytest

import batch_reads


@pytest.fixture
def conn(pg_url):
    c = psycopg2.connect(pg_url, options="-c statement_timeout=5000 -c timezone=UTC")
    yield c
    c.rollback()
    c.close()


def _timeout(conn):
    with conn.cursor() as cur:
        cur.execute("SHOW statement_timeout")
        return cur.fetchone()[0]


def test_rows_come_back_and_the_connections_timeout_is_restored(conn):
    out = batch_reads.fetch_all(conn, [("SELECT 1 AS a", None), ("SELECT %s::text AS b", ("x",))])
    assert out == [[{"a": 1}], [{"b": "x"}]]
    assert _timeout(conn) == "5s"


def test_a_slow_batch_is_cut_off_at_its_own_budget_not_the_connections(conn, monkeypatch):
    monkeypatch.setattr(batch_reads, "BATCH_TIMEOUT_MS", 300)
    with pytest.raises(psycopg2.errors.QueryCanceled):
        batch_reads.fetch_all(conn, [("SELECT pg_sleep(2) AS a", None)])   # under 5 s alone, over the batch's 0.3 s
    assert _timeout(conn) == "5s"
