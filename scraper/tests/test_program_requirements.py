"""Program requirements: how the Program Requirements tab becomes a tree.

The fixture is the real Computer Science BSCS requirements tab, captured
2026-11-20 and trimmed after the Systems concentration.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.dirname(os.path.dirname(__file__))))
import program_requirements_scrape  # noqa: E402
from program_requirements import parse_range, parse_requirements  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "catalog", "programs")


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return fh.read()


def areas(result, title):
    section = next(s for s in result["sections"] if s["title"] == title)
    return {a["title"]: a["items"] for a in section["areas"]}


RESULT = parse_requirements(fixture("requirements_bscs.html"))
CS = areas(RESULT, "Computer Science Requirements")


def test_sections_concentrations_and_total_hours():
    assert [s["title"] for s in RESULT["sections"]] == [
        "Computer Science Requirements", "Supporting Courses",
        "Computer Science Writing Requirement", "Required General Electives"]
    assert [c["title"] for c in RESULT["concentrations"]][:2] == [
        "Artificial Intelligence Concentration", "Foundations Concentration"]
    assert RESULT["totalHours"] == 133


def test_codes_are_compact_and_or_rows_are_alternatives():
    item = CS["Computer Science Overview"][0]
    assert item["k"] == "course"
    assert [a["codes"] for a in item["alts"]] == [["CS1200"], ["INPR1000"]]
    assert item["alts"][0]["title"] == "First Year Seminar" and item["hours"] == 1


def test_a_course_and_its_lab_are_one_alternative():
    fundamentals = CS["Computer Science Fundamental Courses"]
    both = [i for i in fundamentals if i["k"] == "course" and i["alts"][0]["codes"] == ["CS2000", "CS2001"]]
    assert len(both) == 1 and len(both[0]["alts"]) == 1


def test_prose_before_courses_is_a_note():
    assert CS["Computer Science Fundamental Courses"][0]["k"] == "note"


def test_complete_n_of_the_following_opens_a_group():
    group = CS["Presentation Requirement"][0]
    assert group["k"] == "choose" and group["n"] == 1 and group["hours"] == 4
    assert [o["alts"][0]["codes"] for o in group["options"]][:2] == [["COMM1112"], ["COMM1113"]]
    assert len(group["options"]) == 8


def test_hours_group_has_range_options_and_a_note():
    group = CS["Khoury Approved Electives"][0]
    assert group["n"] is None and group["needHours"] == 12
    assert group["options"][0]["range"] == {"subject": "CS", "min": 2300, "except": ["CS5010"]}
    assert group["options"][4]["alts"][0]["codes"] == ["EECE2322", "EECE2323"]
    assert group["notes"] and "advisor approval" in group["notes"][0]


def test_free_electives_are_a_credits_item():
    electives = areas(RESULT, "Required General Electives")[None][0]
    assert electives["k"] == "credits" and electives["hours"] == 36


def test_concentration_courses_and_or_inside_a_group():
    systems = next(c for c in RESULT["concentrations"] if c["title"] == "Systems Concentration")
    first = systems["areas"][0]["items"][0]
    assert first["k"] == "course"
    assert [a["codes"] for a in first["alts"]] == [["CS4700"], ["CS4730"]]
    last_group = systems["areas"][0]["items"][-1]
    assert last_group["k"] == "choose" and last_group["n"] == 2
    assert [a["codes"] for a in last_group["options"][-1]["alts"]] == [["EECE2160"], ["EECE2322", "EECE2323"]]


def test_page_without_requirements_tab_is_none():
    assert parse_requirements(fixture("major_boston.html")) is None


def test_parse_range():
    assert parse_range("DS 2500 or higher, except DS 4900") == {"subject": "DS", "min": 2500, "except": ["DS4900"]}
    assert parse_range("CS 3000 or higher") == {"subject": "CS", "min": 3000, "except": []}
    assert parse_range("Any course") is None


def test_build_keeps_the_first_page_per_name_and_gates_a_thin_catalog(monkeypatch):
    page = fixture("requirements_bscs.html")
    pages = {
        "/sitemap.xml": "<loc>https://catalog.northeastern.edu/undergraduate/x/cs/bscs/</loc>"
                        "<loc>https://catalog.northeastern.edu/undergraduate/x/cs/bscs-oak/</loc>",
        "/undergraduate/": '<a href="/undergraduate/x/">Khoury</a>',
        "/undergraduate/x/cs/bscs/": page,
        "/undergraduate/x/cs/bscs-oak/": page.replace("133 total", "130 total"),
    }
    result = program_requirements_scrape.build(pages.__getitem__, min_programs=1)
    assert list(result["programs"]) == ["Computer Science, BSCS"]
    assert result["programs"]["Computer Science, BSCS"]["totalHours"] == 133
    try:
        program_requirements_scrape.build(pages.__getitem__, min_programs=2)
    except program_requirements_scrape.ThinCatalog:
        pass
    else:
        raise AssertionError("a thin catalog must not be written")
