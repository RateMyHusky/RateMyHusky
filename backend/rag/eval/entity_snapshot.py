"""Save what the name eval (entity_eval.py) needs from the database: the professor and course
catalog and the approved professor nicknames, as rag.name_catalog.load_catalog reads them,
and optionally the questions already asked in Ask. Read-only: the
session is opened READ ONLY, so nothing here can write.

Run from backend/:
    python -m rag.eval.entity_snapshot                 # catalog -> entity_catalog.json
    python -m rag.eval.entity_snapshot --ask-log       # also ask_log questions -> ask_log_questions.json

Both files are gitignored: the catalog goes stale every refresh, and ask_log holds what
people typed.
"""
import argparse
import json
import os

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_FILE = os.path.join(HERE, "entity_catalog.json")
ASK_LOG_FILE = os.path.join(HERE, "ask_log_questions.json")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ask-log", action="store_true", help="also save ask_log questions")
    args = ap.parse_args()
    load_dotenv(os.path.join(HERE, "..", "..", ".env"))
    url = os.getenv("ORACLE_DATABASE_URL")
    if not url:
        raise SystemExit("ORACLE_DATABASE_URL is not set")
    conn = psycopg2.connect(url)
    conn.set_session(readonly=True)
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT slug, name, name_key, department, total_reviews "
                        "FROM professors_catalog ORDER BY slug")
            profs = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT alias_key, slug FROM professor_aliases "
                        "WHERE status = 'approved' ORDER BY alias_key, slug")
            aliases = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT code, name FROM course_catalog ORDER BY code")
            courses = [dict(r) for r in cur.fetchall()]
            asked = None
            if args.ask_log:
                cur.execute("SELECT query, MIN(created_at) AS first_asked, "
                            "array_agg(DISTINCT professor_slug) FILTER "
                            "(WHERE professor_slug IS NOT NULL) AS slugs, "
                            "array_agg(DISTINCT result_status) AS statuses "
                            "FROM ask_log GROUP BY query ORDER BY MIN(created_at)")
                asked = [{"query": r["query"], "first_asked": r["first_asked"].isoformat()
                          if r["first_asked"] else None, "slugs": r["slugs"] or [],
                          "statuses": r["statuses"] or []} for r in cur.fetchall()]
    finally:
        conn.close()
    with open(CATALOG_FILE, "w", encoding="utf-8") as f:
        json.dump({"professors": profs, "courses": courses, "aliases": aliases}, f,
                  ensure_ascii=False, indent=0)
    print(f"{len(profs)} professors, {len(courses)} courses, {len(aliases)} approved "
          f"nicknames -> {CATALOG_FILE}")
    if asked is not None:
        with open(ASK_LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(asked, f, ensure_ascii=False, indent=1)
        print(f"{len(asked)} distinct ask_log questions -> {ASK_LOG_FILE}")


if __name__ == "__main__":
    main()
