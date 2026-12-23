"""course_teachers' pick line: who to take for a course, from the professors Banner lists for
the coming term, and who rates best overall when that is someone else."""

import pytest

import teaching_history
from tests.test_ask_tools import CS3500_FACTS, _ask, _deps

BREAKDOWN = [
    {"name": "Robin Walters", "slug": "robin-walters", "rating": 4.81, "difficulty": 4.71, "num_ratings": 70},
    {"name": "Jesse Stern", "slug": "jesse-stern", "rating": 4.52, "difficulty": 4.7, "num_ratings": 23},
    {"name": "Jason Hemann", "slug": "jason-hemann", "rating": 4.13, "difficulty": 4.25, "num_ratings": 105},
    {"name": "Kevin Gold", "slug": "kevin-gold", "rating": 5.0, "difficulty": 2.0, "num_ratings": 1},
]


def _run(monkeypatch, q, upcoming, breakdown=BREAKDOWN):
    fn = upcoming if callable(upcoming) else (lambda code: upcoming)
    deps = _deps("course_teachers", courses=["CS3500"], upcoming_fn=fn,
                 course_facts_fn=lambda code: dict(CS3500_FACTS, instructor_breakdown=breakdown))
    payload, _ = _ask(monkeypatch, deps, q)
    return payload


def _term(*slugs):
    return {"term": "Spring 2027", "offered": True, "replaced_by": None,
            "instructors": [{"name": s.replace("-", " ").title(), "slug": s} for s in slugs]}


def test_the_best_teaching_next_term_is_one_line(monkeypatch):
    p = _run(monkeypatch, "best professor for CS3500", _term("robin-walters", "jason-hemann"))
    assert p["message"].startswith(
        "Robin Walters is the top pick for CS3500 (4.81 from 70 ratings) and teaches it in Spring 2027.")
    assert p["upcoming_term"] == "Spring 2027"
    assert {t["slug"]: t["teaching_next"] for t in p["teachers"]}["robin-walters"] is True
    assert "not this term's schedule" not in p["message"]


def test_the_best_not_teaching_next_term_names_both(monkeypatch):
    p = _run(monkeypatch, "best professor for CS3500", _term("jesse-stern", "jason-hemann"))
    assert p["message"].startswith(
        "Of the professors teaching CS3500 in Spring 2027, Jesse Stern is the top pick "
        "(4.52 from 23 ratings). Robin Walters is the top pick overall (4.81 from 70 ratings) "
        "but isn't teaching it in Spring 2027.")
    assert [t["slug"] for t in p["teachers"]][:3] == ["robin-walters", "jesse-stern", "jason-hemann"]


def test_one_professor_listed_is_called_the_only_one(monkeypatch):
    p = _run(monkeypatch, "who is the best teacher for CS3500", _term("jason-hemann"))
    assert p["message"].startswith(
        "Jason Hemann is the only professor listed for CS3500 in Spring 2027 (4.13 from 105 ratings).")


def test_a_one_rating_professor_is_not_the_pick(monkeypatch):
    p = _run(monkeypatch, "best professor for CS3500", _term("kevin-gold", "jason-hemann"))
    assert "Jason Hemann is the top pick (4.13 from 105 ratings)" in p["message"]


@pytest.mark.parametrize("q, phrase", [("best professor for CS3500", "the top pick"),
                                       ("worst professor for CS3500", "the lowest rated")])
def test_no_pick_when_nobody_has_enough_ratings(monkeypatch, q, phrase):
    # Review on #308: a 5.00 from 1 rating was named the pick when everyone had few.
    few = [{"name": "Kevin Gold", "slug": "kevin-gold", "rating": 5.0, "difficulty": 2.0, "num_ratings": 1},
           {"name": "Ann Lee", "slug": "ann-lee", "rating": 1.0, "difficulty": 4.0, "num_ratings": 2}]
    p = _run(monkeypatch, q, None, breakdown=few)
    assert p["message"].startswith(f"No professor has 10 or more ratings for CS3500 yet, too few to name {phrase}.")


def test_a_few_ratings_professor_never_beats_a_well_rated_one(monkeypatch):
    # 5.00 from 4 ratings outscored 3.50 from 40 after shrinkage.
    rows = [{"name": "Kevin Gold", "slug": "kevin-gold", "rating": 5.0, "difficulty": 2.0, "num_ratings": 4},
            {"name": "Ann Lee", "slug": "ann-lee", "rating": 3.5, "difficulty": 3.0, "num_ratings": 40}]
    p = _run(monkeypatch, "best professor for CS3500", None, breakdown=rows)
    assert p["message"].startswith("Ann Lee is the top pick for CS3500 (3.50 from 40 ratings).")


def test_listed_professors_with_too_few_ratings_get_no_pick(monkeypatch):
    rows = BREAKDOWN + [{"name": "Ann Lee", "slug": "ann-lee", "rating": 4.9, "difficulty": 2.0, "num_ratings": 6}]
    p = _run(monkeypatch, "best professor for CS3500", _term("ann-lee"), breakdown=rows)
    assert p["message"].startswith(
        "None of the professors listed for CS3500 in Spring 2027 (Ann Lee) has 10 or more ratings "
        "for it yet. Overall, Robin Walters is the top pick (4.81 from 70 ratings).")


def test_listed_professors_with_no_ratings_are_named(monkeypatch):
    p = _run(monkeypatch, "best professor for CS3500", _term("new-person"))
    assert p["message"].startswith(
        "None of the professors listed for CS3500 in Spring 2027 (New Person) has ratings for it "
        "yet. Overall, Robin Walters is the top pick (4.81 from 70 ratings).")


@pytest.mark.parametrize("q, start", [
    ("easiest professor for CS3500", "Of the professors teaching CS3500 in Spring 2027, Jesse Stern "
                                     "is the easiest (difficulty 4.70, from 23 ratings). Jason Hemann "
                                     "is the easiest overall (difficulty 4.25, from 105 ratings)"),
    ("which prof should I avoid for CS3500", "Of the professors teaching CS3500 in Spring 2027, Jesse "
                                             "Stern is the lowest rated (4.52 from 23 ratings). Jason "
                                             "Hemann is the lowest rated overall"),
])
def test_the_pick_follows_the_ranking_word(monkeypatch, q, start):
    p = _run(monkeypatch, q, _term("jesse-stern", "robin-walters"))
    assert p["message"].startswith(start)


@pytest.mark.parametrize("upcoming, note", [
    ({"term": "Spring 2027", "instructors": [], "offered": True, "replaced_by": None},
     "No professor is listed for CS3500 in Spring 2027 yet."),
    ({"term": "Spring 2027", "instructors": [], "offered": False, "replaced_by": "CS3100"},
     "CS3500 isn't on the Spring 2027 schedule: it was replaced by CS3100."),
    ({"term": "Spring 2027", "instructors": [], "offered": False, "replaced_by": None},
     "CS3500 isn't on the Spring 2027 schedule."),
])
def test_no_one_listed_says_why(monkeypatch, upcoming, note):
    p = _run(monkeypatch, "best professor for CS3500", upcoming)
    assert p["message"].startswith(f"Robin Walters is the top pick for CS3500 (4.81 from 70 ratings). {note}")
    assert "upcoming_term" not in p and all("teaching_next" not in t for t in p["teachers"])
    p = _run(monkeypatch, "who teaches CS3500", upcoming)
    assert p["message"].startswith(note)


def test_no_banner_knowledge_says_nothing_about_the_schedule(monkeypatch):
    p = _run(monkeypatch, "best professor for CS3500", None)
    assert p["message"].startswith("Robin Walters is the top pick for CS3500 (4.81 from 70 ratings). Professors")


def test_an_unreadable_schedule_still_answers_without_mentioning_it(monkeypatch):
    def broken(code):
        raise RuntimeError("banner tables missing")
    p = _run(monkeypatch, "best professor for CS3500", broken)
    assert p["message"].startswith("Robin Walters is the top pick for CS3500 (4.81 from 70 ratings). ")
    assert "schedule doesn't list" not in p["message"]
    assert "not this term's schedule" in p["message"]


def test_who_teaches_lists_next_terms_professors(monkeypatch):
    p = _run(monkeypatch, "who teaches CS3500", _term("jesse-stern", "jason-hemann"))
    assert p["message"].startswith("Listed for CS3500 in Spring 2027: Jesse Stern and Jason Hemann.")


def test_a_next_term_professor_past_the_cap_is_still_listed(monkeypatch):
    many = [{"name": f"Prof {i}", "slug": f"prof-{i}", "rating": 4.0, "difficulty": 3.0,
             "num_ratings": 50 - i} for i in range(15)]
    p = _run(monkeypatch, "best professor for CS3500", _term("prof-14"), breakdown=many)
    assert [t["slug"] for t in p["teachers"]][-1] == "prof-14"


def test_upcoming_instructors_reads_the_latest_term_not_over():
    terms = [{"label": "Fall 2026", "view_only": True, "track": "Semester"},
             {"label": "Spring 2027", "view_only": False, "track": "Semester"}]
    offering = {"subject_course": "CS3800", "pattern": None, "offering_years": None,
                "first_term_code": None, "first_term_label": None, "last_term_label": "Spring 2027",
                "median_section_size": None, "credit_hours": 4, "offered_now": None, "term_labels": None}
    rows = [
        {"instructor_name": "Stern, Jesse", "professor_slug": "jesse-stern", "catalog_name": "Jesse Stern",
         "terms_taught": 3, "last_term_code": 202730, "last_term_label": "Spring 2027",
         "recent_terms": "Spring 2027,Fall 2026", "avg_enrollment": None, "image_url": None,
         "focus_x": None, "focus_y": None, "total_comments": None, "would_take_again_pct": None},
        {"instructor_name": "Walters, Robin", "professor_slug": "robin-walters", "catalog_name": "Robin Walters",
         "terms_taught": 2, "last_term_code": 202710, "last_term_label": "Fall 2026",
         "recent_terms": "Fall 2026", "avg_enrollment": None, "image_url": None,
         "focus_x": None, "focus_y": None, "total_comments": None, "would_take_again_pct": None},
    ]

    def query(sql, params=()):
        return terms if sql == teaching_history.TERMS_SQL else rows

    def query_one(sql, params=()):
        return offering if "banner_course_offerings" in sql else None

    got = teaching_history.upcoming_instructors("CS3800", query, query_one)
    assert got == {"term": "Spring 2027", "instructors": [{"name": "Jesse Stern", "slug": "jesse-stern"}],
                   "offered": True, "replaced_by": None}
    # On the schedule with no professor yet.
    offering["term_labels"] = "Spring 2027,Fall 2026"
    rows[0]["recent_terms"] = "Fall 2026"
    got = teaching_history.upcoming_instructors("CS3800", query, query_one)
    assert got == {"term": "Spring 2027", "instructors": [], "offered": True, "replaced_by": None}
    # Not on it: last ran in Fall 2026.
    offering["term_labels"], offering["last_term_label"] = "Fall 2026", "Fall 2026"
    got = teaching_history.upcoming_instructors("CS3800", query, query_one)
    assert got == {"term": "Spring 2027", "instructors": [], "offered": False, "replaced_by": None}


def test_the_pick_line_names_a_raw_extreme_the_order_ranks_below(monkeypatch):
    # Third review on #308: "A is the lowest rated (1.40 from 200 ratings)" while the list
    # under it showed B at 1.00. The order weighs counts, so the line now says so.
    breakdown = [
        {"name": "Ann Able", "slug": "ann-able", "rating": 1.40, "difficulty": 4.0, "num_ratings": 200},
        {"name": "Ben Bell", "slug": "ben-bell", "rating": 1.00, "difficulty": 4.0, "num_ratings": 10},
        {"name": "Cal Cole", "slug": "cal-cole", "rating": 4.00, "difficulty": 2.0, "num_ratings": 50},
    ]
    p = _run(monkeypatch, "who is the worst professor for CS3500", None, breakdown)
    assert p["message"].startswith(
        "Ann Able is the lowest rated for CS3500 (1.40 from 200 ratings). Ben Bell is rated lower "
        "(1.00 from 10 ratings), but by fewer students.")
