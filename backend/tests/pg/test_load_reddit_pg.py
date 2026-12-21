"""load_reddit's validate() against real PostgreSQL: a mention on a professor the pipeline
hides as inactive is not a problem; a slug no professor has is."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "scraper"))

import load_reddit  # noqa: E402
from tests.pg.pgutil import truncate  # noqa: E402


def test_validate_flags_unknown_slugs_but_not_professors_hidden_as_inactive(pg):
    truncate(pg, "reddit_mentions", "professors", "professors_catalog")
    with pg.cursor() as cur:
        cur.execute("INSERT INTO professors (slug, name, name_key) VALUES "
                    "('olin-guha', 'Olin Guha', 'olin guha'), ('ada-lovelace', 'Ada Lovelace', 'ada lovelace')")
        cur.execute("INSERT INTO professors_catalog (slug, name, name_key) VALUES ('olin-guha', 'Olin Guha', 'olin guha')")
        cur.executemany("INSERT INTO reddit_mentions (mention_id, source_type, source_id, professor_slug, name_key, method) "
                        "VALUES (%s, 'comment', %s, %s, 'k', 'exact')",
                        [("m1", "c1", "olin-guha"), ("m2", "c2", "ada-lovelace"), ("m3", "c3", "olin-guah")])
    pg.commit()
    assert load_reddit.validate(pg) == ["slug not in professors: olin-guah"]
