"""bookmarks.add_bookmark against real PostgreSQL: the cap holds under parallel adds."""

import threading

import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

import bookmarks
from tests.pg.pgutil import scalar, truncate


@pytest.fixture(autouse=True)
def clean(pg, monkeypatch):
    truncate(pg, "bookmarks")
    # The catalog lookup isn't what's tested; every key counts as a real course.
    monkeypatch.setattr(bookmarks, "item_exists", lambda *a: True)


def helpers(conn):
    """query_one and write like server.py's: write commits and returns RETURNING rows."""
    def query_one(sql, params=None):
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            row = cur.fetchone()
        conn.commit()
        return row

    def write(sql, params=None):
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            rows = cur.fetchall() if cur.description else None
        conn.commit()
        return rows
    return query_one, write


def fill(pg, user, n):
    with pg.cursor() as cur:
        cur.executemany("INSERT INTO bookmarks (user_sub, item_type, item_key) VALUES (%s, 'course', %s)",
                        [(user, f"FILL{i}") for i in range(n)])
    pg.commit()


def test_parallel_adds_stop_at_the_cap(pg, pg_url):
    fill(pg, "u1", bookmarks.BOOKMARK_CAP - 1)
    workers = 8
    conns = [psycopg2.connect(pg_url) for _ in range(workers)]
    start = threading.Barrier(workers)
    results = [None] * workers

    def add(i):
        query_one, write = helpers(conns[i])
        # Every worker passes the count before any inserts: that's the race the lock closes.
        counted = query_one("SELECT count(*) AS cnt FROM bookmarks WHERE user_sub = %s", ("u1",))
        assert counted["cnt"] == bookmarks.BOOKMARK_CAP - 1
        start.wait()
        results[i] = bookmarks.add_bookmark("u1", "course", f"NEW{i}",
                                            lambda sql, params=None: counted if "count(*)" in sql else
                                            query_one(sql, params), write)

    threads = [threading.Thread(target=add, args=(i,)) for i in range(workers)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
    finally:
        for c in conns:
            c.close()
    assert sorted(results) == ["limit_reached"] * (workers - 1) + ["ok"]
    assert scalar(pg, "SELECT count(*) FROM bookmarks WHERE user_sub = 'u1'") == bookmarks.BOOKMARK_CAP


def test_the_last_slot_then_the_cap_and_another_user_is_unaffected(pg):
    fill(pg, "u1", bookmarks.BOOKMARK_CAP - 1)
    query_one, write = helpers(pg)
    assert bookmarks.add_bookmark("u1", "course", "LAST", query_one, write) == "ok"
    assert bookmarks.add_bookmark("u1", "course", "OVER", query_one, write) == "limit_reached"
    assert bookmarks.add_bookmark("u2", "course", "LAST", query_one, write) == "ok"
    assert scalar(pg, "SELECT count(*) FROM bookmarks") == bookmarks.BOOKMARK_CAP + 1
