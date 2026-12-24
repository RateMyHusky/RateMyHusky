"""The topic-row answer format: POINT lines (one topic each), SIDE lines (a split opinion) and
PICK (a comparison's winner), next to the old RMP/REDDIT site lines, which still parse."""
from rag.answer_cards import drop_mismatched, flat_answer, parse_reply, strip_tags

REPLY = """ANSWER: Very hard. Students call it one of the hardest CS classes [1][2].
POINT: Workload | Assignments take forever [4]
POINT: Grading | Tough, and the criteria are unclear [5][2]
POINT: Advice | Take it seriously [6]"""


def test_points_parse_in_order_with_labels():
    p = parse_reply(REPLY, 1)
    assert p["summary"].startswith("Very hard.")
    assert [(l["kind"], l["label"], l["entity"]) for l in p["lines"]] == [
        ("point", "Workload", 0), ("point", "Grading", 0), ("point", "Advice", 0)]
    assert p["lines"][1]["text"] == "Tough, and the criteria are unclear [5][2]"
    assert p.get("pick") is None


def test_a_point_may_cite_either_site():
    p = parse_reply(REPLY, 1)
    source_of = ["rmp", "reddit", "rmp", "rmp", "rmp", "reddit"]
    kept = drop_mismatched(p["lines"], source_of, [0] * 6)
    assert [l["label"] for l in kept] == ["Workload", "Grading", "Advice"]


def test_a_point_without_a_citation_or_with_another_entitys_is_dropped():
    p = parse_reply("ANSWER: Yes [1].\nE1 POINT: Lectures | Clear\nE2 POINT: Exams | Fair [1]", 2)
    assert drop_mismatched(p["lines"], ["rmp"], [0]) == []


def test_multi_entity_points_and_pick():
    p = parse_reply("ANSWER: Jude Mathews [1].\nE1 POINT: Teaching | Makes it easy [1]\n"
                    "E2 POINT: Orgo 1 | Goated [2]\nPICK: E1", 2)
    assert [(l["entity"], l["label"]) for l in p["lines"]] == [(0, "Teaching"), (1, "Orgo 1")]
    assert p.get("pick") == 0


def test_a_pick_out_of_range_is_ignored():
    assert parse_reply("ANSWER: X [1].\nE1 POINT: A | b [1]\nPICK: E5", 2).get("pick") is None


def test_sides():
    p = parse_reply("ANSWER: Students are split [1].\nSIDE: Supportive | Explains well [1][3]\n"
                    "SIDE: Critical | Harsh exams [5]", 1)
    assert [(l["kind"], l["label"]) for l in p["lines"]] == [("side", "Supportive"), ("side", "Critical")]


def test_a_point_with_no_label_keeps_its_text():
    p = parse_reply("ANSWER: Yes [1].\nPOINT: Clear lectures [1]", 1)
    assert p["lines"][0]["label"] == "" and p["lines"][0]["text"] == "Clear lectures [1]"


def test_markdown_around_the_tag_and_label():
    p = parse_reply("**ANSWER:** Yes [1].\n- **POINT:** **Lectures** | Clear [1]", 1)
    assert p["lines"][0]["label"] == "Lectures"


def test_old_site_lines_still_parse():
    p = parse_reply("ANSWER: Yes [1].\nRMP: Clear lectures [1]\nREDDIT: Fun [2]", 1)
    assert [(l["source"], l.get("kind", "site")) for l in p["lines"]] == [("rmp", "site"), ("reddit", "site")]


def test_flat_answer_labels_points():
    p = parse_reply(REPLY, 1)
    flat = flat_answer(p["summary"], p["lines"], ["CS3500"])
    assert "Workload: Assignments take forever [4]." in flat and "On RateMyProfessor" not in flat
    p2 = parse_reply("ANSWER: Jude [1].\nE1 POINT: Teaching | Easy to follow [1]\nE2 POINT: Orgo 1 | Goated [2]", 2)
    assert "Ken Chung, orgo 1: Goated [2]." in flat_answer(p2["summary"], p2["lines"], ["Jude Mathews", "Ken Chung"])


def test_the_paragraph_fallback_labels_points():
    out = strip_tags("ANSWER: Yes [1].\nPOINT: Lectures | Clear [1]\nPICK: E1", ["X"], ["rmp"], [0])
    assert out == "Yes [1]. Lectures: Clear [1]"


def _card_run(total_reviews, pick):
    from tests.test_ask_page import _run
    card_lines = {"summary": "Yes, students say his lectures are clear [1].", "pick": pick,
                  "lines": [{"entity": 0, "source": None, "kind": "point", "label": "Lectures",
                             "text": "Clear and well organized [1]"}]}
    payload, _ = _run("is John Rachlin good?", None, card_lines=card_lines,
                      facts={"total_reviews": total_reviews})
    return payload["cards"]["entities"][0]


def test_the_card_carries_the_topic_rows():
    card = _card_run(55, None)
    assert card["points"] == [{"kind": "point", "label": "Lectures", "text": "Clear and well organized [1]"}]
    assert card["says"] == [] and card["pick"] is False


def test_a_pick_shows_only_with_enough_ratings():
    assert _card_run(55, 0)["pick"] is True
    assert _card_run(3, 0)["pick"] is False


def test_a_verdict_that_opens_with_a_name_is_the_pick():
    from rag.chat_answer import verdict_pick
    names = ["Jude Mathews", "Ken Chung"]
    assert verdict_pick("Jude Mathews is best for Orgo 2 [4].", names) == 0
    assert verdict_pick("Ken Chung, mostly [2].", names) == 1
    assert verdict_pick("It depends: Jude Mathews for lectures, Ken Chung for exams.", names) is None
    assert verdict_pick("Students are split.", names) is None
    assert verdict_pick("Ken Chung is the better choice for Orgo 2 [1].", names) == 1
    # Review on #308: a verdict that opens with a name it doesn't recommend.
    assert verdict_pick("Ken Chung is worse for Orgo 2: exams are harsh [2].", names) is None
    assert verdict_pick("Jude Mathews is much harder than Ken Chung, students say [1].", names) is None
    assert verdict_pick("Jude Mathews and Ken Chung are both well liked [1][2].", names) is None
    assert verdict_pick("Jude Mathews is better than Ken Chung for exams [1].", names) is None
    # Third review on #308: each of these gave the first name the badge.
    two = ["John Smith", "Mary Jones"]
    assert verdict_pick("John Smith is best avoided: students say his exams are unfair [1].", two) is None
    assert verdict_pick("John Smith is clear in lectures, but Mary Jones is the better choice [2].", two) is None
    assert verdict_pick("John Smith is better for theory, Mary Jones for practice [1][2].", two) is None
    assert verdict_pick("John Smith is the better lecturer but the harsher grader; take Mary Jones [3].", two) is None
    assert verdict_pick("John Smith is the clear pick [1]. Mary Jones grades harder [2].", two) == 0


def test_points_that_say_nothing_are_dropped():
    from rag.answer_cards import drop_empty_points
    rows = [{"kind": "point", "label": "Workload", "text": "No specific praise or criticism found in comments [5]"},
            {"kind": "point", "label": "Exams", "text": "Reviews don't mention a curve [2]"},
            {"kind": "point", "label": "Lectures", "text": "Clear, with no specific gaps [1]"},
            {"kind": "side", "label": "Critical", "text": "No praise for the exams [3]"}]
    assert [r["label"] for r in drop_empty_points(rows)] == ["Lectures", "Critical"]


# --- tighter verdicts ---

def test_tighten_verdict_cuts_a_long_one_at_its_first_clause():
    from rag.answer_cards import tighten_verdict
    v = ("Reviews don't say whether he curves exams; students note exams are easy to study for "
         "because they mirror homework problems [1].")
    assert tighten_verdict(v) == "Reviews don't say whether he curves exams."


def test_tighten_verdict_drops_numbers_the_card_shows():
    from rag.answer_cards import tighten_verdict
    assert (tighten_verdict("Avoid Pandurangan Chandrasekaran – lowest rated in the course (2.65 from 34 ratings).")
            == "Avoid Pandurangan Chandrasekaran – lowest rated in the course.")
    assert (tighten_verdict("CS4410 Compilers is the hardest CS course, difficulty 4.89/5 from 63 ratings.")
            == "CS4410 Compilers is the hardest CS course.")


def test_tighten_verdict_leaves_a_short_one_alone():
    from rag.answer_cards import tighten_verdict
    v = "Jude Mathews is the best for Orgo 2: students say she makes concepts easy [4]."
    assert tighten_verdict(v) == v
    assert tighten_verdict("Yes, students say his lectures are clear [1].") == "Yes, students say his lectures are clear [1]."


def test_rows_that_restate_ratings_are_dropped():
    from rag.answer_cards import drop_empty_points
    rows = [{"kind": "point", "label": "Rating", "text": "Lower overall rating than Jude [5]"},
            {"kind": "point", "label": "Ratings", "text": "4.7 overall [1]"},
            {"kind": "point", "label": "Lectures", "text": "Clear [1]"}]
    assert [r["label"] for r in drop_empty_points(rows)] == ["Lectures"]
