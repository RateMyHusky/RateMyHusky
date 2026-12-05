"""One name to catalog professors and courses (rag/name_resolver.py): the tiers tried in
order, the first that finds anything wins."""
import pytest

from rag.name_resolver import resolve
from tests.name_catalog_fixture import CAT


@pytest.mark.parametrize("text, how, ids", [
    ("cs 3500", "code", ["CS3500"]),
    ("CS 9999", "none", []),                        # a code the catalog lacks: no one
    ("olin guha", "full", ["olin-guha"]),
    ("Prof. Olin Guha", "full", ["olin-guha"]),
    ("Laney Strange", "full", ["elena-strange"]),   # an approved nickname
    ("Silvio Moreira", "full", ["silvio-amir-alves-moreira"]),     # name_key words
    ("Michael Power", "full", ["michael-power", "michael-power-2"]),
    ("Data Science", "title", ["DS2000"]),          # its own course, not DS3000
    ("Discrete Structures", "title", ["CS1800", "CS5002"]),
    ("Lee", "surname", ["ann-lee", "jung-lee"]),
    ("Proffesor Gold", "surname", ["kevin-gold", "natalia-gold"]),
    ("Stavros", "part", ["stavros-tripakis"]),                  # a first name
    ("Alves", "part", ["maria-alves-costa", "silvio-amir-alves-moreira"]),   # middle names
    ("Christo Wilson", "full", ["christopher-wilson"]),     # a static alias
    ("Stav Tripakis", "partial", ["stavros-tripakis"]),
    ("Charles Cox III", "full", ["charles-cox-iii"]),
    ("Charls Cox III", "closest", ["charles-cox-iii"]),
    ("Algorithms", "title_part", ["CS3000"]),
    ("data science", "title", ["DS2000"]),
    ("Science", "title_part", ["DS2000", "DS3000"]),
    ("the class", "none", []),
    ("", "none", []),
])
def test_resolve(text, how, ids):
    r = resolve(text, CAT)
    assert (r.how, [e.id for e in r.candidates]) == (how, ids)


def test_one_exact_candidate_is_sure_and_several_are_not():
    assert resolve("olin guha", CAT).sure is True
    assert resolve("Lee", CAT).sure is False


def test_closest_is_sure_only_for_a_typo_with_the_first_name_right():
    assert resolve("Stavros Tripaski", CAT).sure is True
    kim = resolve("Anna Kim", CAT)
    assert (kim.how, kim.sure, [e.id for e in kim.candidates]) == ("closest", False, ["hanna-kim"])


def test_several_with_one_name_are_ordered_by_reviews():
    assert [e.id for e in resolve("Michael Power", CAT).candidates] == \
        ["michael-power", "michael-power-2"]


def test_no_catalog_resolves_nothing():
    r = resolve("Olin Guha", None)
    assert (r.how, r.candidates) == ("none", ())


# ── what a question names, and what to do about each name ──

from rag.name_resolver import decide, find_mentions  # noqa: E402


def _found(q, classifier):
    return [(m.text, [e.id for e in m.resolution.candidates])
            for m in find_mentions(q, classifier, CAT)]


@pytest.mark.parametrize("q, classifier, want", [
    # The classifier's fuller name, placed where the question says "guha".
    ("thoughts on prof guha and his exams", ["Olin Guha"], [("Olin Guha", ["olin-guha"])]),
    # The question's order, not the classifier's or the catalog's.
    ("compare Prof Guha and Lee", ["Lee", "Olin Guha"],
     [("Olin Guha", ["olin-guha"]), ("Lee", ["ann-lee", "jung-lee"])]),
    ("I need sleep: Guha or Lee?", ["Lee", "Guha"],
     [("Guha", ["olin-guha"]), ("Lee", ["ann-lee", "jung-lee"])]),
    # "Will smith" starts with an everyday word: only the classifier can call it a name.
    ("Will smith teach CS3500 next fall?", ["Smith"],
     [("Smith", ["ann-smith", "will-smith"]), ("CS3500", ["CS3500"])]),
    ("what does the professor page say about Lee", ["Lee"], [("Lee", ["ann-lee", "jung-lee"])]),
    # Found in the question itself: a whole title (not the title inside it), a code, a name.
    ("is Foundations of Data Science hard", [], [("Foundations of Data Science", ["DS3000"])]),
    ("is olin guha good for cs 3500", ["CS3500", "Guha"],
     [("olin guha", ["olin-guha"]), ("cs 3500", ["CS3500"])]),
    ("Is Charles Cox III good", [], [("Charles Cox III", ["charles-cox-iii"])]),
    # Two classifier names for one person are one name.
    ("is Olin Guha hard", ["Guha", "Olin Guha"], [("Olin Guha", ["olin-guha"])]),
    # Neither the classifier nor the question's certain names: the strict surname read.
    ("what do people say about Guha's exams", [], [("Guha", ["olin-guha"])]),
    # A classifier name the catalog has no one for gives way to one it has.
    ("which CS course has Guha's reviews", ["CS course", "Guha"], [("Guha", ["olin-guha"])]),
])
def test_find_mentions(q, classifier, want):
    assert _found(q, classifier) == want


def test_a_question_past_the_gate_limit_names_no_one():
    assert find_mentions("Olin Guha " * 200, ["Olin Guha"], CAT) == []


def test_no_catalog_names_no_one():
    assert find_mentions("is Olin Guha hard", ["Olin Guha"], None) == []


def _decide(q, classifier, picked=()):
    return decide(find_mentions(q, classifier, CAT)[0], list(picked))


def test_a_surname_several_share_asks_which():
    d = _decide("is Lee good", ["Lee"])
    assert (d.kind, d.bare, d.suggested) == ("ask", True, False)
    assert [e.id for e in d.candidates] == ["ann-lee", "jung-lee"]


def test_a_picked_professor_is_answered():
    d = _decide("is Lee good", ["Lee"], ["jung-lee"])
    assert (d.kind, d.entity.id) == ("answer", "jung-lee")


def test_a_close_name_that_may_be_someone_else_is_a_suggestion():
    d = _decide("is Anna Kim good", ["Anna Kim"])
    assert (d.kind, d.suggested, [e.id for e in d.candidates]) == ("ask", True, ["hanna-kim"])


def test_a_typo_with_the_first_name_right_is_answered_with_what_was_typed():
    d = _decide("is Stavros Tripaski hard", ["Stavros Tripaski"])
    assert (d.kind, d.entity.id, d.corrected_from) == \
        ("answer", "stavros-tripakis", "Stavros Tripaski")


@pytest.mark.parametrize("q, classifier, corrected", [
    ("thoughts on prof guha", ["Guha"], None),          # part of the name: nothing to correct
    ("is cs 3500 hard", [], None),
    ("how is Laney Strange", ["Laney Strange"], "Laney Strange"),   # a nickname
    ("is Stav Tripakis hard", ["Stav Tripakis"], "Stav Tripakis"),
])
def test_corrected_from_only_when_the_typed_words_arent_the_name(q, classifier, corrected):
    d = _decide(q, classifier)
    assert d.kind == "answer" and d.corrected_from == corrected


def test_two_professors_with_one_name_carry_what_tells_them_apart():
    d = _decide("is Michael Power good", ["Michael Power"])
    assert (d.kind, d.bare) == ("ask", False)
    assert [(e.name_key, e.total_reviews) for e in d.candidates] == \
        [("michael j power", 9), ("michael power", 4)]


def test_a_name_with_no_one_is_none():
    assert _decide("is Zzyzx good", ["Zzyzx"]).kind == "none"


@pytest.mark.parametrize("q, want", [
    # With no names from the classifier, a surname the question reads as a name is taken
    # with the name words around it: "raj venkat" is Rajagopal Venkatesaramani, not Arpit Raj.
    ("tell me about professor raj venkat", [("raj venkat", ["rajagopal-venkatesaramani"])]),
    ("Hi, tell me about Professor Raj Venkat", [("Raj Venkat", ["rajagopal-venkatesaramani"])]),
    # A run of words that is no one's name is no one ("White Hall" is a building).
    ("which professors in White Hall are good", []),
    ("what about Raj's exams", [("Raj", ["arpit-raj"])]),
    # An everyday word joins the name only capitalised as one: "West" here, not "west".
    ("Is Richard West a good professor", [("Richard West", ["richard-west"])]),
    ("is Richard west of campus", [("Richard", ["suzanne-richard"])]),
])
def test_the_fallback_reads_the_whole_name(q, want):
    assert _found(q, []) == want


def test_a_capitalised_full_name_with_an_everyday_word_is_named_beside_a_code():
    # Found moving the old scanner's cases over: the code is certain, so the surname
    # fallback never runs, and "Will Smith" has to be read as a full name to count.
    assert [sorted(m.ids) for m in find_mentions("Is Will Smith teaching CS3500?", [], CAT)] == \
        [["will-smith"], ["CS3500"]]
    assert [sorted(m.ids) for m in find_mentions("will smith teach CS3500 next fall?", [], CAT)] == \
        [["CS3500"]]


def test_a_course_title_typo_is_answered_with_what_was_typed():
    d = _decide("is Algorithms and Datta hard", ["Algorithms and Datta"])
    assert (d.kind, d.entity.id, d.corrected_from) == ("answer", "CS3000", "Algorithms and Datta")


# ── nicknames: review_agent approves one first-name word ("jay" for Arjun Guha) ──

def _nicknamed():
    from rag.name_catalog import build_catalog
    return build_catalog([{"slug": "arjun-guha", "name": "Arjun Guha", "total_reviews": 9},
                          {"slug": "angelina-jay", "name": "Angelina Jay", "total_reviews": 3},
                          {"slug": "christopher-wilson", "name": "Christopher Wilson"}], [],
                         [{"alias_key": "jay", "slug": "arjun-guha"}], {"chris": {"christopher"}})


def test_an_approved_nickname_with_the_surname_is_that_professor():
    cat = _nicknamed()
    r = resolve("Jay Guha", cat)
    assert (r.how, [e.id for e in r.candidates]) == ("full", ["arjun-guha"])
    [m] = find_mentions("is Jay Guha good", [], cat)        # the question's own words too
    assert m.ids == {"arjun-guha"}


def test_an_approved_nickname_alone_asks_against_the_surname_it_also_is():
    r = resolve("Jay", _nicknamed())
    assert (r.how, [e.id for e in r.candidates]) == ("surname", ["arjun-guha", "angelina-jay"])


def test_a_word_alias_alone_finds_the_first_names_it_stands_for():
    r = resolve("Chris", _nicknamed())
    assert (r.how, [e.id for e in r.candidates]) == ("part", ["christopher-wilson"])


def _one_persons_aliases():
    """'katherine zhang' -> Zhiyuan Zhang and 'r cole eidson' -> Robert Eidson are one
    person's aliases (prof_aliases.ALIAS_MAP), not nicknames; 'chris' is a nickname."""
    from prof_aliases import WORD_ALIAS
    from rag.name_catalog import build_catalog
    return build_catalog([{"slug": "zhiyuan-zhang", "name": "Zhiyuan Zhang"},
                          {"slug": "zhiyuan-li", "name": "Zhiyuan Li"},
                          {"slug": "robert-eidson", "name": "Robert Eidson"},
                          {"slug": "robert-smith", "name": "Robert Smith"},
                          {"slug": "christopher-xu", "name": "Christopher Xu"}], [], [], WORD_ALIAS)


def test_one_persons_alias_never_stands_for_another_professor_with_that_first_name():
    cat = _one_persons_aliases()
    assert resolve("Katherine Li", cat).candidates == ()
    assert [e.id for e in resolve("Katherine Zhang", cat).candidates] == ["zhiyuan-zhang"]
    assert [e.id for e in resolve("Katherine", cat).candidates] == ["zhiyuan-zhang"]
    assert [e.id for e in resolve("Cole", cat).candidates] == ["robert-eidson"]


def test_a_nickname_many_aliases_share_still_stands_for_everyone_with_that_first_name():
    cat = _one_persons_aliases()
    assert [e.id for e in resolve("Chris Xu", cat).candidates] == ["christopher-xu"]
    assert [e.id for e in resolve("Chris", cat).candidates] == ["christopher-xu"]


def test_an_exact_full_name_beats_a_word_alias_for_the_same_name():
    # The catalog lists Greg Aloupis twice; "greg" also stands for "gregory".
    from rag.name_catalog import build_catalog
    cat = build_catalog([{"slug": "greg-aloupis", "name": "Greg Aloupis"},
                         {"slug": "gregory-aloupis", "name": "Gregory Aloupis"}], [], [],
                        {"greg": {"gregory"}})
    r = resolve("greg aloupis", cat)
    assert (r.how, [e.id for e in r.candidates]) == ("full", ["greg-aloupis"])
