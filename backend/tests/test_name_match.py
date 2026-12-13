"""Closest-match name resolution (rag/name_match.py), the resolver's last tier: only for a
name nothing matched exactly, never over a whole question."""
import pytest

from rag import name_match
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


def test_a_name_that_finds_no_one_is_not_retried_on_the_whole_question():
    # Review finding: "Is Stavros Tripaski fair?" found a Professor Fair by the question.
    from rag.name_resolver import find_mentions
    cat = build_catalog(PROFESSORS + [{"slug": "pat-fair", "name": "Pat Fair"}], COURSES)
    assert [m.ids for m in find_mentions("Is Stavros Tripaski fair?", ["Stavros Tripaski"], cat)] \
        == [{"stavros-tripakis"}]


# ── Ask's replies for a close name ──

def _resolving_deps(classifier):
    from rag.name_resolver import find_mentions
    from tests.test_chat_question import _disambiguation_deps
    return _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": classifier,
                           "professor_or_course": None, "message": None},
        cache_get_fn=lambda key: None,
        mentions_fn=lambda q, names: find_mentions(q, names, NAMES))


def test_a_misspelled_title_before_a_shared_surname_asks_which_one():
    # "Proffesor" is a title, so this is a surname two professors share, not a near miss.
    from rag.chat_question import handle_question
    payload, code = handle_question("Is Proffesor Gold good?", "user-123",
                                    _resolving_deps(["Proffesor Gold"]))
    assert code == 200 and payload["mode"] == "disambiguation" and payload["ambiguous"] == "Gold"
    assert payload["message"].startswith("Several professors named Gold have reviews:")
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


def test_ask_offers_one_close_professor_as_a_question():
    from rag.chat_question import handle_question
    payload, code = handle_question("Is Anna Kim good?", "user-123", _resolving_deps(["Anna Kim"]))
    assert payload["mode"] == "disambiguation"
    assert payload["message"] == ("No professor named Anna Kim has reviews. "
                                  "Did you mean Hanna Kim (Math)? Pick them if so.")


def test_a_course_title_is_only_near_one_with_the_same_first_letter():
    # A typo seldom hits the first letter, and skipping those keeps the scan cheap.
    assert name_match.closest("Lgorithms and Data", NAMES) is None


# ── issue 274: students type surnames in lower case ──

def test_a_lower_case_surname_the_classifier_listed_is_matched():
    cat = build_catalog(PROFESSORS + [{"slug": "karl-lieberherr", "name": "Karl Lieberherr"}],
                        COURSES)
    found = name_match.closest("lieberher", cat, kinds=("professor",), listed=True)
    assert [m.id for m in found["matches"]] == ["karl-lieberherr"]
    assert found["sure"] is False     # a surname alone, near: offered, not answered
    assert name_match.closest("lieberher", cat) is None      # not listed: still unmatched


def test_a_listed_everyday_word_still_finds_nothing():
    assert name_match.closest("class", NAMES, kinds=("professor",), listed=True) is None
