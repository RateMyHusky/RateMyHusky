"""PR 221 re-review: the Ask index copies every review, so a review moderation hides on the
professor's page could still be quoted by Ask. Evidence is now kept only while its source
row passes the same moderation filter the pages use."""
import moderation
from rag.chat_retrieve import _evidence_mod_clause, entity_block, fetch_evidence
from rag.name_catalog import Entity


def _enforcing(monkeypatch):
    monkeypatch.setenv("MODERATION_ENFORCE", "true")


def test_no_filter_when_moderation_shows_everything(monkeypatch):
    monkeypatch.delenv("MODERATION_ENFORCE", raising=False)
    assert _evidence_mod_clause(moderation.sql_filter) == ""
    assert _evidence_mod_clause(None) == ""


def test_each_source_is_checked_against_its_own_row(monkeypatch):
    _enforcing(monkeypatch)
    clause = _evidence_mod_clause(moderation.sql_filter)
    rmp, reddit = clause.split("WHEN 'reddit'")
    assert "FROM rmp_reviews r" in rmp and moderation.sql_filter("r") in rmp
    assert "FROM reddit_text t" in reddit and moderation.sql_filter("t") in reddit
    # Unknown sources are never shown, and the rmp id cast can't fail on a non-numeric ref.
    assert clause.rstrip().endswith("ELSE false END")
    assert "e.source_ref ~ '^[0-9]+$'" in clause


def _evidence_db(captured):
    def query_fn(sql, params):
        captured.append(sql)
        if "plainto_tsquery" in sql:
            return [{"id": 1, "r": 0.9}, {"id": 2, "r": 0.5}]
        if "WHERE id IN" in sql:
            # The blocked review (id 2) is what the moderation clause removes.
            keep = [1] if "mod_action" in sql else [1, 2]
            return [{"id": i, "source": "rmp", "body": f"review {i} " * 30} for i in keep]
        return []
    return query_fn


def test_fetch_evidence_drops_what_moderation_hides(monkeypatch):
    _enforcing(monkeypatch)
    captured = []
    got = fetch_evidence("dana-whitfield", None, "is she clear", None, _evidence_db(captured),
                         mod=moderation.sql_filter)
    assert [c["source_id"] for c in got] == [1]
    hydrate = [s for s in captured if "WHERE id IN" in s]
    assert hydrate and "mod_action" in hydrate[0]


def test_an_entity_block_passes_the_moderation_filter_to_the_evidence(monkeypatch):
    _enforcing(monkeypatch)
    captured = []
    db = _evidence_db(captured)
    entity_block("is she clear", Entity("professor", "dana-whitfield", "Dana Whitfield"), db,
                 lambda sql, params=(): None, limit=8, rmp_mod=moderation.sql_filter)
    hydrate = [s for s in captured if "WHERE id IN" in s]
    assert hydrate and all("mod_action" in s for s in hydrate)
