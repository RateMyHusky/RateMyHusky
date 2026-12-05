"""Closest-match name resolution (rag/name_match.py) and where retrieval uses it: only for a
name nothing matched exactly, never over a whole question."""
import pytest

from rag import chat_retrieve, entity_mentions, name_match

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
]
COURSES = [{"code": "CS1800", "name": "Discrete Structures"},
           {"code": "CS5002", "name": "Discrete Structures"},
           {"code": "CS3000", "name": "Algorithms and Data"}]
NAMES = entity_mentions.load_names(
    lambda sql, params: PROFESSORS if "professors" in sql else COURSES)


def _closest(hint):
    found = name_match.closest(hint, NAMES)
    if not found:
        return None
    return found["kind"], [m.get("slug") or m.get("code") for m in found["matches"]]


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
