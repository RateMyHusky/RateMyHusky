"""load_reddit follows the professor merges, so a reload keeps merged rows on the survivor."""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))

from load_reddit import follow_merges  # noqa: E402

MERGED = {"larry-ginsberg": "laurance-ginsberg", "becky-r": "rebeca-r", "rebeca-x": "rebeca-r"}


def row(sid, slug, mid=None):
    return {"mention_id": mid or f"{sid}-{slug}", "source_type": "comment", "source_id": sid,
            "professor_slug": slug}


def test_rows_on_a_merged_away_slug_move_to_the_survivor():
    assert follow_merges([row("c1", "larry-ginsberg"), row("c2", "other")], MERGED) == [
        dict(row("c1", "larry-ginsberg"), professor_slug="laurance-ginsberg"), row("c2", "other")]


def test_a_comment_the_survivor_already_has_is_dropped_wherever_it_comes_first():
    rows = [row("c1", "larry-ginsberg"), row("c1", "laurance-ginsberg"),
            row("c2", "becky-r"), row("c2", "rebeca-x")]           # two losers, one survivor
    assert [(r["source_id"], r["professor_slug"], r["mention_id"]) for r in follow_merges(rows, MERGED)] == [
        ("c1", "laurance-ginsberg", "c1-laurance-ginsberg"), ("c2", "rebeca-r", "c2-becky-r")]


def test_the_default_map_is_the_committed_merge_list():
    from prof_aliases import MERGED_SLUGS
    assert follow_merges([row("c1", "larry-ginsberg")])[0]["professor_slug"] == MERGED_SLUGS["larry-ginsberg"]
