"""Closest-match name resolution (rag/name_match.py) and where retrieval uses it: only for a
name nothing matched exactly, never over a whole question."""
import pytest

from rag import chat_retrieve, name_match
from rag.name_catalog import build_catalog

PROFESSORS = [
    {"slug": "stavros-tripakis", "name": "Stavros Tripakis", "department": "Khoury"},
    {"slug": "walter-schnyder", "name": "Walter Schnyder", "department": "Khoury"},
    {"slug": "christopher-wilson", "name": "Christopher Wilson", "department": "Khoury"},
    {"slug": "rajagopal-venkatesaramani", "name": "Rajagopal Venkatesaramani",
     "department": "Khoury"},
    {"slug": "leena-razzaq", "name": "Leena Razzaq", "department": "Khoury"},
    {"slug": "kevin-gold", "name": "Kevin Gold", "department": "Khoury"},
    {"slug": "natalia-gold", "name": "Natalia Gold", "department": "Math"},
    {"slug": "kyle-wholey", "name": "Kyle Wholey", "department": "English"},
    {"slug": "ann-woolley", "name": "Ann Woolley", "department": "Biology"},
    {"slug": "bo-cass", "name": "Bo Cass", "department": "Art"},
    {"slug": "jo-hill", "name": "Jo Hill", "department": "Art"},
    {"slug": "hanna-kim", "name": "Hanna Kim", "department": "Math", "name_key": "hanna kim",
     "total_reviews": 12},
    {"slug": "akshar-varma", "name": "Akshar Varma", "department": "Khoury"},
    {"slug": "diane-lee", "name": "Diane Lee", "department": "Math"},
]
COURSES = [{"code": "CS1800", "name": "Discrete Structures"},
           {"code": "CS5002", "name": "Discrete Structures"},
           {"code": "CS3000", "name": "Algorithms and Data"}]
NAMES = build_catalog(PROFESSORS, COURSES)


def _closest(hint):
    found = name_match.closest(hint, NAMES)
    if not found:
        return None
    return found["kind"], [m.id for m in found["matches"]]


@pytest.mark.parametrize("hint, want", [
    ("Stavros Tripaski", ("professor", ["stavros-tripakis"])),     # a typo in the surname
    ("Schnydee", ("professor", ["walter-schnyder"])),
    ("Prof Schnydee", ("professor", ["walter-schnyder"])),
    ("Christo Wilson", ("professor", ["christopher-wilson"])),     # a short first name
    ("raj venkat", ("professor", ["rajagopal-venkatesaramani"])),  # both names cut short
    ("Leena R", ("professor", ["leena-razzaq"])),                  # an initial
    ("Algorithms and Datta", ("course", ["CS3000"])),
    ("Discrete Structres", ("course", ["CS1800", "CS5002"])),      # two courses: ask which
    ("Proffesor Gold", ("professor", ["kevin-gold", "natalia-gold"])),
])
def test_a_near_miss_finds_the_closest(hint, want):
    assert _closest(hint) == want


@pytest.mark.parametrize("hint", [
    "class", "chill",              # a letter from Cass and Hill: everyday words stay unmatched
    "algo", "calc 2", "orgo 1",    # nicknames aren't misspellings
    "the class", "intro to programming", "Best AI", "", None,
    "Stavros",                     # a first name alone: name search's job, not a near surname
    "tripaski",                    # a lone word only counts with a capital, as names are typed
])
def test_words_that_arent_a_near_name_find_nothing(hint):
    assert name_match.closest(hint, NAMES) is None


def test_no_catalog_finds_nothing():
    assert name_match.closest("Stavros Tripaski", None) is None


# ── retrieval: the only place it runs ──

@pytest.fixture
def stub_blocks(monkeypatch):
    monkeypatch.setattr(chat_retrieve, "_professor_block",
                        lambda ent, *a, **k: {"professor_slug": ent["slug"], "entity_key": ent["slug"]})
    monkeypatch.setattr(chat_retrieve, "fetch_course_facts",
                        lambda code, *a, **k: {"code": code, "name": "Algorithms and Data"})
    monkeypatch.setattr(chat_retrieve, "fetch_evidence", lambda *a, **k: [])
    monkeypatch.setattr(chat_retrieve, "resolve_course_by_name", lambda *a, **k: [])


def _retrieve(hint, closest_fn, prof_search=lambda h, limit=1: []):
    return chat_retrieve.retrieve(f"is {hint} hard", hint, lambda *a, **k: [],
                                  lambda *a, **k: None, prof_search, closest_fn=closest_fn)


def test_retrieval_answers_about_the_one_closest_professor(stub_blocks):
    r = _retrieve("Stavros Tripaski", lambda h: name_match.closest(h, NAMES))
    assert r["professor_slug"] == "stavros-tripakis" and r["corrected_from"] == "Stavros Tripaski"


def test_retrieval_asks_which_when_several_are_as_close(stub_blocks):
    r = _retrieve("Proffesor Gold", lambda h: name_match.closest(h, NAMES))
    assert r["kind"] == "professor_suggestions"
    assert [m["slug"] for m in r["matches"]] == ["kevin-gold", "natalia-gold"]


def test_retrieval_answers_about_the_closest_course(stub_blocks):
    r = _retrieve("Algorithms and Datta", lambda h: name_match.closest(h, NAMES))
    assert r["course_code"] == "CS3000" and r["corrected_from"] == "Algorithms and Datta"


def test_an_exact_match_never_reaches_the_closest_match(stub_blocks):
    calls = []
    r = _retrieve("Gold", lambda h: calls.append(h),
                  prof_search=lambda h, limit=1: [{"slug": "kevin-gold", "name": "Kevin Gold"}])
    assert r["professor_slug"] == "kevin-gold" and calls == []


def test_a_failing_closest_match_finds_nothing(stub_blocks):
    def boom(h):
        raise RuntimeError("catalog down")
    r = _retrieve("Stavros Tripaski", boom)
    assert r["entity_key"] is None and r["professor_slug"] is None


def test_ask_offers_the_closest_professors_as_a_choice():
    from rag.chat_question import handle_question
    from tests.test_chat_question import _disambiguation_deps
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": ["Proffesor Gold"],
                           "professor_or_course": None, "message": None},
        prof_search_fn=lambda hint, limit=None: [],
        cache_get_fn=lambda key: None,
        retrieve_fn=lambda q, hint, pinned_slug=None: {
            "kind": "professor_suggestions",
            "matches": [{"slug": "kevin-gold", "name": "Kevin Gold", "department": "Khoury"},
                        {"slug": "natalia-gold", "name": "Natalia Gold", "department": "Math"}]})
    payload, code = handle_question("Is Proffesor Gold good?", "user-123", deps)
    assert code == 200 and payload["mode"] == "disambiguation"
    assert payload["message"].startswith("No professor named Proffesor Gold has reviews. Did you mean")
    assert [m["slug"] for m in payload["matches"]] == ["kevin-gold", "natalia-gold"]


# ── review findings: a close name may be someone else ──

@pytest.mark.parametrize("hint, sure", [
    ("Stavros Tripaski", True),     # first name right, the surname a typo away
    ("Christo Wilson", True),       # the start of the first name
    ("raj venkat", True),
    ("Proffesor Gold", False),      # two Golds: a choice either way
    ("Anna Kim", False),            # Anna Kim may have no reviews; Hanna Kim isn't her
    ("akshar verma", False),        # a surname two letters off: ask
    ("Schnydee", False),            # a surname alone, near: Peterson is not Petersen
])
def test_only_a_match_the_name_can_only_mean_is_sure(hint, sure):
    found = name_match.closest(hint, NAMES)
    assert found and found["sure"] is sure


def test_a_first_name_this_far_off_is_not_a_match():
    assert name_match.closest("Dan Lee", NAMES) is None        # Diane Lee


def test_everyday_words_alone_find_nothing():
    assert name_match.closest("that prof", NAMES) is None


def test_suggestions_carry_what_tells_same_named_professors_apart():
    m = name_match.closest("Anna Kim", NAMES)["matches"][0]
    assert (m.name_key, m.total_reviews) == ("hanna kim", 12)


def test_retrieval_asks_about_a_close_name_it_isnt_sure_of(stub_blocks):
    r = _retrieve("Anna Kim", lambda h: name_match.closest(h, NAMES))
    assert r["kind"] == "professor_suggestions"
    assert [m["slug"] for m in r["matches"]] == ["hanna-kim"]


def test_a_hint_that_finds_no_one_is_not_retried_on_the_whole_question(stub_blocks):
    # Review finding: "Is Stavros Tripaski fair?" found a Professor Fair by the question.
    def search(term, limit=1):
        return [{"slug": "pat-fair", "name": "Pat Fair"}] if "fair" in term.lower() else []
    r = chat_retrieve.retrieve("Is Stavros Tripaski fair?", "Stavros Tripaski",
                               lambda *a, **k: [], lambda *a, **k: None, search,
                               closest_fn=lambda h: name_match.closest(h, NAMES))
    assert r["professor_slug"] == "stavros-tripakis"


def test_ask_offers_one_close_professor_as_a_question():
    from rag.chat_question import handle_question
    from tests.test_chat_question import _disambiguation_deps
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": ["Anna Kim"],
                           "professor_or_course": None, "message": None},
        prof_search_fn=lambda hint, limit=None: [],
        cache_get_fn=lambda key: None,
        retrieve_fn=lambda q, hint, pinned_slug=None: {
            "kind": "professor_suggestions",
            "matches": [{"slug": "hanna-kim", "name": "Hanna Kim", "department": "Math"}]})
    payload, code = handle_question("Is Anna Kim good?", "user-123", deps)
    assert payload["mode"] == "disambiguation"
    assert payload["message"] == ("No professor named Anna Kim has reviews. "
                                  "Did you mean Hanna Kim (Math)? Pick them if so.")


def test_a_course_title_is_only_near_one_with_the_same_first_letter():
    # A typo seldom hits the first letter, and skipping those keeps the scan cheap.
    assert name_match.closest("Lgorithms and Data", NAMES) is None
