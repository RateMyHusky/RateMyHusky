"""The moderation columns db/postgres declares on reddit_text and rmp_reviews: the Reddit
loader clears a comment's verdict when its text changes, and moderate_backfill.py checks
for the columns instead of adding them."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "scraper"))

import load_reddit  # noqa: E402
import moderate_backfill  # noqa: E402
from tests.pg.pgutil import rows, truncate  # noqa: E402

TARGETS = {t["table"]: t for t in moderate_backfill.TARGETS}


def _upsert(conn, body, reset=True):
    with conn.cursor() as cur:
        cur.execute(load_reddit.text_upsert_sql(reset),
                    ("c1", "comment", "NEU", body, 3, None, None, body, False, None))
    conn.commit()


def _verdict(conn):
    (row,) = rows(conn, "SELECT body, mod_action, mod_reason, mod_checked_at IS NOT NULL AS checked "
                        "FROM reddit_text WHERE source_id = 'c1'")
    return row


def _score(conn, action="allow"):
    with conn.cursor() as cur:
        cur.execute("UPDATE reddit_text SET mod_action = %s, mod_reason = 'r', "
                    "mod_checked_at = now() WHERE source_id = 'c1'", (action,))
    conn.commit()


def test_the_schema_has_the_moderation_columns(pg):
    with pg.cursor() as cur:
        assert load_reddit.has_moderation_columns(cur)
    for target in TARGETS.values():
        assert moderate_backfill.missing_columns(pg, target) == []


def test_an_edited_comment_loses_its_verdict(pg):
    truncate(pg, "reddit_text")
    _upsert(pg, "Her lectures are clear.")
    _score(pg)
    # The same text again keeps the verdict.
    _upsert(pg, "Her lectures are clear.")
    assert _verdict(pg) == {"body": "Her lectures are clear.", "mod_action": "allow",
                            "mod_reason": "r", "checked": True}
    # An edit clears it, so enforcement hides the new text until it is scored again.
    _upsert(pg, "Something else entirely now.")
    assert _verdict(pg) == {"body": "Something else entirely now.", "mod_action": None,
                            "mod_reason": None, "checked": False}


def test_without_the_columns_the_loader_still_runs(pg):
    """A database loaded before the README's migration: the weekly refresh mustn't fail."""
    cur = pg.cursor()
    try:
        for c in ("mod_action", "mod_reason", "mod_checked_at"):
            cur.execute(f"ALTER TABLE reddit_text DROP COLUMN {c} CASCADE")
        assert not load_reddit.has_moderation_columns(cur)
        cur.execute("TRUNCATE reddit_text CASCADE")
        cur.execute(load_reddit.text_upsert_sql(False),
                    ("c1", "comment", "NEU", "body", 3, None, None, "body", False, None))
        cur.execute("SELECT count(*) FROM reddit_text")
        assert cur.fetchone() == (1,)
    finally:
        pg.rollback()


def test_the_backfill_names_a_missing_column_instead_of_adding_it(pg, monkeypatch):
    with pg.cursor() as cur:
        cur.execute("ALTER TABLE rmp_reviews DROP COLUMN mod_reason")
    # missing_columns reads inside this transaction, then rolls it back (restoring the column).
    assert moderate_backfill.missing_columns(pg, TARGETS["rmp_reviews"]) == ["mod_reason"]
    assert moderate_backfill.missing_columns(pg, TARGETS["rmp_reviews"]) == []
    monkeypatch.setattr(moderate_backfill, "missing_columns", lambda conn, target: ["mod_reason"])
    with pytest.raises(SystemExit, match="db/postgres/README.md"):
        moderate_backfill.require_columns(pg, TARGETS["rmp_reviews"])
