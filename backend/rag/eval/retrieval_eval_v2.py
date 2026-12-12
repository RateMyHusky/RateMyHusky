import os, sys, json, argparse, re
from collections import defaultdict
from psycopg2.extras import RealDictCursor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from rag.eval.eval_common import ask_professor
from rag.name_catalog import load_catalog
from rag.eval.eval_common import connect as _connect

_STOP = {"is", "a", "an", "the", "professor", "prof", "dr", "good", "how",
         "hard", "does", "what", "are", "of", "for", "to", "should", "i",
         "take", "class", "with", "as", "beginner", "fair", "grader",
         "harsh", "still", "teaching", "record", "lectures", "homework",
         "much", "assign", "students", "saying", "about", "summarize",
         "reviews", "only", "negative", "positive", "pros", "cons", "and",
         "exams", "similar", "to", "his", "her", "tell", "me", "good"}


def make_fns(conn):
    def query(sql, params=None):
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(sql, params or ())
        return cur.fetchall()

    def query_one(sql, params=None):
        rows = query(sql, params)
        return rows[0] if rows else None
    return query, query_one


def _name_tokens(q):
    """Heuristic gate stand-in: capitalized words that aren't sentence-initial stopwords —
    a crude 'extract the professor name from the question'."""
    cleaned = re.sub(r"[^\w\s]", " ", q)
    toks = [t for t in cleaned.split() if t.lower() not in _STOP and len(t) > 1]
    return " ".join(toks)


def evaluate(eval_set, catalog):
    """For each question, the professor Ask settles on when the classifier names the
    question's name tokens (eval_common.ask_professor). Judge correctness per the
    question's expected behavior."""
    by_cat = defaultdict(lambda: {"correct": 0, "total": 0, "detail": []})
    for ex in eval_set:
        cat = ex["category"]; expect = ex["expect"]
        hint = _name_tokens(ex["question"])
        got = ask_professor(ex["question"], [hint] if hint else [], catalog)
        # judge
        if expect.startswith("slug:") and "|" not in expect:
            ok = (got == expect.split(":", 1)[1])
        elif expect.startswith("slug:") and "|" in expect:  # comparison: resolving EITHER named prof counts (single-entity retriever can't do both)
            ok = got in expect.split(":", 1)[1].split("|")
        elif expect == "ambiguous":
            # correct = does NOT confidently lock to one specific prof when many share the surname.
            ok = (got is None)
        elif expect.startswith("out_of_scope"):
            # correct behavior = NOT answered as a single-prof RAG (got should be None or clearly not a confident named match)
            ok = (got is None)
        else:
            ok = False
        by_cat[cat]["total"] += 1
        by_cat[cat]["correct"] += 1 if ok else 0
        by_cat[cat]["detail"].append({"q": ex["question"], "got": got, "expect": expect, "ok": ok})
    return by_cat


def main():
    p = argparse.ArgumentParser(description="Retrieval bake-off v2 (all categories).")
    p.add_argument("--run", action="store_true")
    args = p.parse_args()
    if not args.run:
        print("use --run"); return
    eval_set = json.load(open(os.path.join(os.path.dirname(__file__), "eval_set_v2.json"), encoding="utf-8"))
    conn = _connect()
    query, _query_one = make_fns(conn)
    res = evaluate(eval_set, load_catalog(query))
    print("\n===== name resolver =====")
    tot_c = tot_n = 0
    for cat in sorted(res):
        c, n = res[cat]["correct"], res[cat]["total"]
        tot_c += c; tot_n += n
        print(f"  {cat:<22} {c}/{n}")
    print(f"  {'OVERALL':<22} {tot_c}/{tot_n} = {tot_c/tot_n:.0%}")
    conn.close()


if __name__ == "__main__":
    main()
