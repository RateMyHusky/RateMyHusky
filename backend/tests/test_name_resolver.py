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
    ("Christoph Wilson", "partial", ["christopher-wilson"]),  # the start of the first name
    ("Christo Wilson", "full", ["christopher-wilson"]),  # prof_aliases.ALIAS_MAP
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


def test_a_surname_that_looks_like_a_title_still_resolves():
    # "Doctorow" scores 0.86 against "doctor": it must be read as the name it is.
    from rag.name_catalog import build_catalog
    from rag.name_resolver import decide, find_mentions
    cat = build_catalog([{"slug": "cory-doctorow", "name": "Cory Doctorow"},
                         {"slug": "cory-smith", "name": "Cory Smith"}], [], ())
    assert [e.id for e in resolve("Cory Doctorow", cat).candidates] == ["cory-doctorow"]
    assert resolve("Doctorow", cat).how == "surname"
    assert resolve("Prof Doctorow", cat).how == "surname"
    (m,) = find_mentions("is Cory Doctorow a good professor", [], cat)
    d = decide(m)
    assert (d.kind, d.entity.id, d.corrected_from) == ("answer", "cory-doctorow", None)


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
                         [{"alias_key": "jay", "slug": "arjun-guha"}])


def test_an_approved_nickname_with_the_surname_is_that_professor():
    cat = _nicknamed()
    r = resolve("Jay Guha", cat)
    assert (r.how, [e.id for e in r.candidates]) == ("full", ["arjun-guha"])
    [m] = find_mentions("is Jay Guha good", [], cat)        # the question's own words too
    assert m.ids == {"arjun-guha"}


def test_an_approved_nickname_alone_asks_against_the_surname_it_also_is():
    r = resolve("Jay", _nicknamed())
    assert (r.how, [e.id for e in r.candidates]) == ("surname", ["arjun-guha", "angelina-jay"])


def test_an_alias_map_nickname_finds_no_one():
    """Ask doesn't read prof_aliases.ALIAS_MAP: it asks for the full name the site lists.
    "bill goldman" -> William Goldman and "katherine zhang" -> Zhiyuan Zhang are entries
    there, so neither the nickname alone nor with the surname may name them."""
    from rag.name_catalog import build_catalog
    cat = build_catalog([{"slug": "william-goldman", "name": "William Goldman"},
                         {"slug": "zhiyuan-zhang", "name": "Zhiyuan Zhang"},
                         {"slug": "christopher-wilson", "name": "Christopher Wilson"}], [])
    for typed in ("Bill", "Bill Goldman", "Katherine", "Katherine Zhang"):
        assert resolve(typed, cat).candidates == (), typed
    # Nor inside a question, where the surname alone could be picked out.
    for q in ("is Bill good", "is Bill Goldman good", "how is Katherine Zhang"):
        assert find_mentions(q, [], cat) == [], q
    # The start of the listed first name is still that name, not a nickname.
    r = resolve("Chris Wilson", cat)
    assert (r.how, [e.id for e in r.candidates]) == ("partial", ["christopher-wilson"])


def test_an_exact_full_name_beats_a_longer_first_name_it_starts():
    # The catalog lists Greg Aloupis twice; "greg" also starts "gregory".
    from rag.name_catalog import build_catalog
    cat = build_catalog([{"slug": "greg-aloupis", "name": "Greg Aloupis"},
                         {"slug": "gregory-aloupis", "name": "Gregory Aloupis"}], [])
    r = resolve("greg aloupis", cat)
    assert (r.how, [e.id for e in r.candidates]) == ("full", ["greg-aloupis"])


# ── exact names in the question come first, whatever kinds the classifier's tool allows ──

@pytest.mark.parametrize("q, kinds, want", [
    ("is Olin Guha good for CS3500", ("professor",), {"olin-guha", "CS3500"}),
    ("is CS3500 hard with Olin Guha", ("course",), {"CS3500", "olin-guha"}),
    ("how tough is Discrete Structures with Olin Guha", ("professor",),
     {"olin-guha", "CS1800", "CS5002"}),
    ("is Olin Guha good for CS3500", (), {"olin-guha", "CS3500"}),
])
def test_exact_names_are_found_whatever_the_kinds(q, kinds, want):
    found = set().union(*(m.ids for m in find_mentions(q, [], CAT, kinds=kinds)))
    assert found == want


def test_kinds_limit_the_surname_fallback():
    # "Hall" alone is a loose reading: a professor tool makes it, a course tool doesn't.
    assert any("judith-hall" in m.ids for m in find_mentions("is Hall strict", [], CAT,
                                                             kinds=("professor",)))
    assert find_mentions("is Hall strict", [], CAT, kinds=("course",)) == []


def test_a_classifier_name_of_the_wrong_kind_never_hides_an_exact_name():
    # Listed as a professor, "Discrete Structures" finds no one; the question's exact title
    # still asks which course.
    q = "is Discrete Structures with Olin Guha hard"
    found = find_mentions(q, [("Discrete Structures", "professor")], CAT, kinds=("professor",))
    assert [sorted(m.ids) for m in found] == [["CS1800", "CS5002"], ["olin-guha"]]


def test_a_classifier_name_still_narrows_an_exact_name():
    q = "is Discrete Structures hard"
    found = find_mentions(q, [("CS1800", "course")], CAT, kinds=("course",))
    assert [sorted(m.ids) for m in found] == [["CS1800"]]


def test_a_classifier_name_that_narrows_an_exact_name_stays_exact():
    from rag.name_resolver import Mention, Resolution, _merge
    both = Resolution("full", (CAT.professors["will-smith"], CAT.professors["ann-smith"]), False)
    one = Resolution("full", (CAT.professors["will-smith"],), True)
    question = Mention("Smith", 3, 8, "question", both, exact=True)
    classifier = Mention("Will Smith", 3, 8, "classifier", one)
    [kept] = _merge([question, classifier])
    assert kept.ids == {"will-smith"} and kept.exact


def test_a_name_the_question_only_hints_at_is_not_exact():
    found = find_mentions("is Hall strict", [], CAT, kinds=("professor",))
    assert found and not any(m.exact for m in found)


def test_an_exact_professor_is_never_cut_for_the_limit():
    found = find_mentions("who teaches CS3500 and DS2000 with Will Smith", [], CAT)
    assert [sorted(m.ids) for m in found] == [["CS3500"], ["will-smith"]]


def test_the_limit_still_keeps_the_first_names_when_no_professor_is_cut():
    found = find_mentions("compare CS3500, DS2000 and CS1800", [], CAT)
    assert [sorted(m.ids) for m in found] == [["CS3500"], ["DS2000"]]


# ── issue 274: course nicknames ──

def _nickname_catalog():
    from rag.name_catalog import build_catalog
    return build_catalog(
        [{"slug": "karl-lieberherr", "name": "Karl Lieberherr", "department": "Khoury"}],
        [{"code": "CS2500", "name": "Fundamentals of Computer Science 1"},
         {"code": "CS2510", "name": "Fundamentals of Computer Science 2"},
         {"code": "CS3500", "name": "Object-Oriented Design"},
         {"code": "CS5004", "name": "Object-Oriented Design"},
         {"code": "CS3000", "name": "Algorithms and Data"},
         {"code": "CS5800", "name": "Algorithms"}])


@pytest.mark.parametrize("name, want", [
    ("fundies 2", ["CS2510"]), ("Fundies II", ["CS2510"]), ("fundies 1", ["CS2500"]),
    ("OOD", ["CS3500"]), ("fundies", ["CS2500", "CS2510"]),
    ("algo", ["CS3000", "CS5800"]),     # undergraduate and graduate Algorithms
])
def test_a_course_nickname_resolves(name, want):
    from rag.name_resolver import resolve
    r = resolve(name, _nickname_catalog(), "course")
    assert r.how == "nickname" and [e.id for e in r.candidates] == want


def test_a_course_nickname_is_never_a_professor():
    from rag.name_resolver import resolve
    assert resolve("ood", _nickname_catalog(), "professor").candidates == ()


def test_questions_with_nicknames_and_a_lower_case_misspelling_find_their_names():
    from rag.name_resolver import decide, find_mentions
    cat = _nickname_catalog()
    m = find_mentions("fundies 2 hard?", [("fundies 2", "course")], cat)
    assert decide(m[0]).kind == "answer" and decide(m[0]).entity.id == "CS2510"
    m = find_mentions("is lieberher a good professor", [("lieberher", "professor")], cat)
    d = decide(m[0])
    assert d.kind == "ask" and d.suggested and [e.id for e in d.candidates] == ["karl-lieberherr"]
