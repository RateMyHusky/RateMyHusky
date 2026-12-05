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
    ("Stavros", "first", ["stavros-tripakis"]),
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
