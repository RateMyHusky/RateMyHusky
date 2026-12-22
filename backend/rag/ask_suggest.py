"""Questions Ask suggests for a professor or course, from what its reviews talk about.

No model call: the topics a professor's (or course's) RateMyProfessor comments mention most,
by a plain pattern count in one query, each turned into a question that names no one. The
server reads such a question as about the page it was asked on (chat_question.with_page),
and right after an answer as a follow-up to it (chat_question.with_previous): every question
here says "the class", "the exams" and so on, which is_follow_up reads.
"""

# (topic, Postgres regex over a comment, question). Order breaks ties.
TOPICS = [
    ("exams", r"\m(exams?|midterms?|finals?|tests?)\M", "How are the exams?"),
    ("workload", r"\m(homework|assignments?|workload|problem sets?|psets?)\M", "Is the workload heavy?"),
    ("lectures", r"\m(lectures?|lecturer)\M", "Are the lectures clear?"),
    ("grading", r"\m(grading|grader|grades harshly|harsh grad)", "Is the grading fair?"),
    ("curve", r"\m(curves?|curved)\M", "Does the class curve?"),
    ("attendance", r"\m(attendance|mandatory)\M", "Does the class take attendance?"),
    ("projects", r"\m(group projects?|team projects?|groups?)\M", "Does the class have group projects?"),
    ("office_hours", r"office hours", "Are the office hours helpful?"),
    ("quizzes", r"\m(quiz|quizzes)\M", "Does the class have quizzes?"),
    ("textbook", r"\m(textbook|readings?)\M", "Do you need the textbook?"),
]
DEFAULT_ORDER = ("exams", "workload", "lectures")
# Exams, workload and lectures come up in nearly every review, so on their own every page
# would suggest the same three. A less common topic that at least this share of a page's
# comments mention is what sets it apart, and it is suggested second.
DISTINCT_SHARE = 0.05
BEST_FOR_COURSE = "Who is the best professor for this course?"
SUGGESTION_COUNT = 5
# A topic counts once this many comments mention it.
MIN_MENTIONS = 2

_QUESTION = {t: q for t, _p, q in TOPICS}


def _counts_sql(where):
    cols = ", ".join(f"COUNT(*) FILTER (WHERE rr.comment ~* %s) AS {t}" for t, _p, _q in TOPICS)
    return f"SELECT COUNT(*) AS total, {cols} FROM rmp_reviews rr WHERE {where}"


def _ranked(counts, total=0):
    """Topics to suggest, in order: the common ones (DEFAULT_ORDER topics) by mentions,
    alternating with the distinctive ones (any other topic at least DISTINCT_SHARE of the
    comments mention, and MIN_MENTIONS), a common one first; then the rest mentioned."""
    order = {t: i for i, (t, _p, _q) in enumerate(TOPICS)}
    by_mentions = lambda ts: sorted(ts, key=lambda t: (-(counts.get(t) or 0), order[t]))
    common = by_mentions(DEFAULT_ORDER)
    floor = max(MIN_MENTIONS, DISTINCT_SHARE * total)
    others = [t for t, _p, _q in TOPICS if t not in DEFAULT_ORDER]
    distinct = by_mentions(t for t in others if (counts.get(t) or 0) >= floor)
    rest = by_mentions(t for t in others if t not in distinct and (counts.get(t) or 0) >= MIN_MENTIONS)
    mixed = []
    for i in range(max(len(common), len(distinct))):
        mixed += common[i:i + 1] + distinct[i:i + 1]
    return mixed + rest


def suggestions(kind, entity_id, query_one_fn, rmp_mod=lambda alias="": ""):
    """Up to SUGGESTION_COUNT questions for a professor (slug) or course (code), most
    talked-about topic first; a course's list opens with who is best for it. The defaults
    when the reviews can't be read or say little."""
    patterns = tuple(p for _t, p, _q in TOPICS)
    mod = rmp_mod("rr")
    if kind == "professor":
        row = query_one_fn(
            _counts_sql(f"rr.name_key = (SELECT name_key FROM professors_catalog WHERE slug = %s)"
                        f" AND rr.comment IS NOT NULL{mod}"),
            patterns + (entity_id,))
    else:
        row = query_one_fn(
            _counts_sql(f"rr.course_code = %s AND rr.comment IS NOT NULL{mod}"), patterns + (entity_id,))
    topics = _ranked({t: int((row or {}).get(t) or 0) for t, _p, _q in TOPICS},
                     int((row or {}).get("total") or 0))
    questions = [_QUESTION[t] for t in topics]
    if kind == "course":
        questions = [BEST_FOR_COURSE] + questions
    return questions[:SUGGESTION_COUNT]


def selftest():
    fails = []

    def check(label, cond):
        if not cond:
            fails.append(label)
        print(("PASS" if cond else "FAIL") + ": " + label)

    seen = {}

    def one(counts):
        def query_one(sql, params):
            seen["sql"], seen["params"] = sql, params
            return counts
        return query_one

    q = suggestions("professor", "john-rachlin", one(
        {"total": 100, "curve": 9, "quizzes": 3, "exams": 40, "lectures": 50, "workload": 10, "attendance": 1}))
    check("the most-mentioned common topic first", q[0] == "Are the lectures clear?")
    check("a distinctive topic second", q[1] == "Does the class curve?")
    check("then the next common one", q[2] == "How are the exams?")
    check("a rare topic under the share comes after", q[3:5] == ["Is the workload heavy?", "Does the class have quizzes?"])
    check("a topic under the minimum is left out", "Does the class take attendance?" not in q)
    check("professor query keys on the slug", seen["params"][-1] == "john-rachlin"
          and "professors_catalog" in seen["sql"])
    c = suggestions("course", "CS3800", one(None))
    check("course opens with who is best", c[0] == BEST_FOR_COURSE)
    check("no counts -> defaults", c[1:4] == ["How are the exams?", "Is the workload heavy?", "Are the lectures clear?"])
    check("course query keys on the code", seen["params"][-1] == "CS3800" and "course_code" in seen["sql"])
    check("at most SUGGESTION_COUNT", len(c) <= SUGGESTION_COUNT)
    check("moderation filter is applied",
          "AND hidden" in (suggestions("course", "X", one(None), rmp_mod=lambda a="": " AND hidden = false") and seen["sql"]))
    check("every question names no one and reads as a follow-up", all(
        any(w in qq for w in ("the ", "this course")) for qq in list(_QUESTION.values()) + [BEST_FOR_COURSE]))
    print("ALL PASS" if not fails else f"{len(fails)} FAIL")
    return not fails


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    print("Import-only module; use --selftest")
