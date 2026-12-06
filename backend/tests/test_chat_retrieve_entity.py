"""Ask's facts and reviews for one catalog entity the resolver settled on
(chat_retrieve.entity_block): no name search on the way."""
import pytest

from rag import chat_retrieve
from rag.name_catalog import Entity

GUHA = Entity("professor", "olin-guha", "Olin Guha", "Khoury", "olin guha", 30)
OOD = Entity("course", "CS3500", "Object-Oriented Design")


@pytest.fixture
def stubs(monkeypatch):
    calls = []
    monkeypatch.setattr(chat_retrieve, "fetch_facts",
                        lambda slug, *a, **k: calls.append(("facts", slug)) or {"kind": "professor"})
    monkeypatch.setattr(chat_retrieve, "fetch_course_facts",
                        lambda code, *a, **k: calls.append(("course", code))
                        or ({"code": code, "name": "Object-Oriented Design"} if code == "CS3500" else {}))
    monkeypatch.setattr(chat_retrieve, "fetch_evidence",
                        lambda slug, code, *a, **k: [{"id": f"{slug or code}-1"}])
    return calls


def _block(entity, **kw):
    return chat_retrieve.entity_block("is it hard", entity, lambda *a, **k: [],
                                      lambda *a, **k: None, **kw)


def test_a_professor_block(stubs):
    b = _block(GUHA)
    assert (b["professor_slug"], b["entity_key"], b["entity_name"]) == \
        ("olin-guha", "olin-guha", "Olin Guha")
    assert b["comment_count"] == 1 and ("facts", "olin-guha") in stubs
    assert "corrected_from" not in b


def test_a_course_block(stubs):
    b = _block(OOD)
    assert (b["course_code"], b["entity_key"], b["professor_slug"]) == ("CS3500", "CS3500", None)
    assert b["comments"] == [{"id": "CS3500-1"}]


def test_corrected_from_passes_through(stubs):
    assert _block(GUHA, corrected_from="Olin Guah")["corrected_from"] == "Olin Guah"
    assert _block(OOD, corrected_from="Object Oriented Desing")["corrected_from"] == \
        "Object Oriented Desing"


def test_a_course_with_no_facts_is_no_entity(stubs):
    b = _block(Entity("course", "CS9999", "Gone"))
    assert b["entity_key"] is None and b["course_code"] is None
