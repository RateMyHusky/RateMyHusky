"""Ask answer cards: the model's tagged reply becomes a one-line answer plus one line per site,
and a line that cites another site's (or entity's) quotes never reaches the page."""
from rag.answer_cards import (cards_enabled, parse_reply, drop_mismatched, flat_answer,
                              strip_tags, card_facts)


def test_cards_enabled_rule():
    assert cards_enabled(None) is True
    assert cards_enabled(" ON ") is True and cards_enabled("1") is True
    for raw in ("off", "0", "false", "oops", ""):
        assert cards_enabled(raw) is False, raw


def test_parse_single_entity():
    got = parse_reply("ANSWER: Clear but tough. [1]\nRMP: Clear lectures [1][2]\nREDDIT: Curves the final [3]", 1)
    assert got["summary"] == "Clear but tough. [1]"
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "Clear lectures [1][2]"},
                            {"entity": 0, "source": "reddit", "text": "Curves the final [3]"}]


def test_parse_no_answer_line_is_none():
    assert parse_reply("RMP: x [1]", 1) is None
    assert parse_reply("She is a fair grader [1] and students like her.", 1) is None
    assert parse_reply("", 1) is None


def test_parse_tolerates_markdown_and_case():
    got = parse_reply("**ANSWER:** a\n- **rmp:** b [1]\n• Reddit: c [2]", 1)
    assert got["summary"] == "a"
    assert [(l["source"], l["text"]) for l in got["lines"]] == [("rmp", "b [1]"), ("reddit", "c [2]")]


def test_parse_single_entity_accepts_e1():
    got = parse_reply("ANSWER: a\nE1 RMP: b [1]", 1)
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "b [1]"}]


def test_parse_multi_needs_entity_number():
    got = parse_reply("ANSWER: a\nE1 RMP: b [1]\nREDDIT: c [5]\nE3 RMP: d [2]\nE2 REDDIT: e [6]", 2)
    assert [(l["entity"], l["source"]) for l in got["lines"]] == [(0, "rmp"), (1, "reddit")]


def test_parse_continuation_and_duplicates():
    got = parse_reply("ANSWER: a\nRMP: clear lectures\n  and fair exams [1]\nRMP: tough curve [2]\nNOTE: ignored", 1)
    assert got["lines"] == [{"entity": 0, "source": "rmp",
                             "text": "clear lectures and fair exams [1] tough curve [2]"}]


def test_drop_mismatched():
    source_of = ["rmp", "rmp", "reddit", "reddit"]
    entity_of = [0, 0, 0, 1]
    lines = [
        {"entity": 0, "source": "reddit", "text": "clear lectures [1]"},   # [1] is RMP
        {"entity": 0, "source": "rmp", "text": "no citation at all"},
        {"entity": 0, "source": "rmp", "text": "out of range [9]"},
        {"entity": 0, "source": "reddit", "text": "other entity's quote [4]"},
        {"entity": 0, "source": "rmp", "text": "fair [1][2]"},
        {"entity": 0, "source": "reddit", "text": "curves [3]"},
    ]
    kept = drop_mismatched(lines, source_of, entity_of)
    assert [l["text"] for l in kept] == ["fair [1][2]", "curves [3]"]


def test_flat_answer_single_and_multi():
    lines = [{"entity": 0, "source": "rmp", "text": "Clear lectures [1]"},
             {"entity": 0, "source": "reddit", "text": "Curves the final [2]."}]
    assert flat_answer("Clear but tough.", lines, ["Dana Whitfield"]) == (
        "Clear but tough. On RateMyProfessor: Clear lectures [1]. On Reddit: Curves the final [2].")
    multi = [{"entity": 0, "source": "rmp", "text": "clear [1]"},
             {"entity": 1, "source": "reddit", "text": "fast [5]"}]
    assert flat_answer("Whitfield is rated higher.", multi, ["Dana Whitfield", "Sam Okafor"]) == (
        "Whitfield is rated higher. Dana Whitfield, on RateMyProfessor: clear [1]. "
        "Sam Okafor, on Reddit: fast [5].")


def test_strip_tags():
    assert strip_tags("ANSWER: a\nRMP: b [1]") == "a On RateMyProfessor: b [1]"
    assert strip_tags("**E2 REDDIT:** c [3]\nplain") == "E2 on Reddit: c [3] plain"


def test_card_facts_professor_whitelist():
    facts = {"kind": "professor", "name": "Dana Whitfield", "department": "Computer Science",
             "courses": [f"CS{i}000 Course {i}" for i in range(1, 9)], "avg_rating": 3.9,
             "difficulty": 3.6, "would_take_again_pct": 71, "total_reviews": 42,
             "total_comments": 30, "instructor_breakdown": [{"name": "x"}],
             "last_reviewed": "2024-01-01", "secret": "do not send"}
    got = card_facts(facts, "dana-whitfield", None)
    assert got == {"kind": "professor", "name": "Dana Whitfield", "department": "Computer Science",
                   "professor_slug": "dana-whitfield", "course_code": None,
                   "courses": ["CS1000", "CS2000", "CS3000", "CS4000", "CS5000", "CS6000"],
                   "rating": 3.9, "difficulty": 3.6, "would_take_again_pct": 71, "total_reviews": 42}
    sparse = card_facts({"kind": "professor", "name": "Ann Lee"}, "ann-lee", None)
    assert sparse["department"] is None and sparse["rating"] is None and sparse["courses"] == []


def test_card_facts_course():
    facts = {"kind": "course", "code": "CS3500", "name": "Object-Oriented Design",
             "department": "Computer Science", "avg_rating": 3.5, "avg_difficulty": 3.0,
             "recent_professors": ["A", "B", "C", "D", "E"], "instructor_breakdown": [{"name": "A"}],
             "last_reviewed": "2024-11-02"}
    got = card_facts(facts, None, None)
    assert got == {"kind": "course", "name": "Object-Oriented Design", "department": "Computer Science",
                   "professor_slug": None, "course_code": "CS3500",
                   "recent_professors": ["A", "B", "C", "D"], "rating": 3.5, "difficulty": 3.0,
                   "would_take_again_pct": None, "total_reviews": None}


# ── Task 2: the cards prompt and generate() ──
from rag import chat_answer
from rag.chat_answer import SYSTEM_PROMPT, CARDS_SYSTEM_PROMPT, generate

RMP_C = {"source": "rmp", "body": "Her lectures are clear."}
REDDIT_C = {"source": "reddit", "subreddit": "NEU", "score": 3, "body": "She curves the final."}


class FakeAdapter:
    def __init__(self, reply):
        self.reply, self.system, self.user = reply, None, None

    def synthesize(self, system, user, max_tokens=250):
        self.system, self.user = system, user
        return {"text": self.reply, "tokens_used": 10}


def _one(comments):
    return {"facts": {"kind": "professor", "name": "Dana Whitfield"}, "comments": comments,
            "professor_slug": "dana-whitfield"}


def test_old_prompt_unchanged():
    assert SYSTEM_PROMPT.endswith("When several entities are provided, briefly address EACH one.")
    assert "Output: 2–4 sentences." in SYSTEM_PROMPT
    assert "RMH-CANARY-7Q" in CARDS_SYSTEM_PROMPT
    assert "Never call a RateMyProfessor review a Reddit post" in CARDS_SYSTEM_PROMPT
    assert "Output: 2–4 sentences." not in CARDS_SYSTEM_PROMPT
    assert '("E1 POINT: …", "E2 POINT: …")' in CARDS_SYSTEM_PROMPT and "RMP: <summary" not in CARDS_SYSTEM_PROMPT


def _plain(cards):
    """The system prompt for one professor with comments, no follow-up and no breakdown."""
    from rag.chat_answer import system_prompt
    return system_prompt(cards, multi=False, previous=False, ranking=False, follow_up=False,
                         no_comments=False)


def test_each_situational_part_is_sent_only_when_it_applies():
    # Rules 9-11, the comparison part and the no-comments sentence: word for word what the
    # full prompt says, sent only with the questions they are for.
    from rag import chat_answer as ca
    from rag.chat_question import answer_question
    a = FakeAdapter("ANSWER: She is fair [1].")
    generate("is she good?", _one([RMP_C]), a, cards=True)
    for part in (ca._RULE_PREVIOUS, ca._RULE_RANKING, ca._RULE_FOLLOW_UP, ca._CARDS_MULTI,
                 ca._CARDS_NO_COMMENTS):
        assert part not in a.system
    assert len(a.system) < len(CARDS_SYSTEM_PROMPT) - 1200
    generate(answer_question("is she good? Follow-up: any quizzes?"), _one([RMP_C]), a,
             cards=True, previous_answer="Yes, students say so [1].")
    assert ca._RULE_PREVIOUS in a.system and ca._RULE_FOLLOW_UP in a.system
    course = {"kind": "course", "name": "OOD", "course_code": "CS3500",
              "instructor_breakdown": [{"name": "X", "rating": 4.0, "difficulty": 3.0, "num_ratings": 20}]}
    generate("best prof for CS3500", [{"facts": course, "comments": [RMP_C]}], a, cards=True)
    assert ca._RULE_RANKING in a.system and ca._CARDS_MULTI not in a.system
    generate("compare", [_one([RMP_C]), {**_one([RMP_C]), "professor_slug": "x"}], a, cards=True)
    assert a.system.endswith(ca._CARDS_MULTI)
    generate("is she good?", _one([]), a, cards=True)
    assert ca._CARDS_NO_COMMENTS in a.system
    # Everything at once is the full prompt, as before.
    assert ca.system_prompt(True) == CARDS_SYSTEM_PROMPT and ca.system_prompt(False) == SYSTEM_PROMPT


def test_generate_cards_off_uses_old_prompt():
    a = FakeAdapter("She is fair [1].")
    gen = generate("is she good?", _one([RMP_C]), a, cards=False)
    assert a.system == _plain(cards=False) and gen["card_lines"] is None
    assert gen["text"] == "She is fair [1]."


def test_generate_reads_the_switch(monkeypatch):
    monkeypatch.setenv("ASK_ANSWER_CARDS", "off")
    a = FakeAdapter("She is fair [1].")
    generate("q", _one([RMP_C]), a)
    assert a.system == _plain(cards=False)
    monkeypatch.delenv("ASK_ANSWER_CARDS")
    generate("q", _one([RMP_C]), a)
    assert a.system == _plain(cards=True)


def test_generate_cards_parsed():
    a = FakeAdapter("ANSWER: Clear. [1]\nRMP: Clear lectures [1][2]\nREDDIT: Curves [3]")
    gen = generate("q", _one([RMP_C, RMP_C, REDDIT_C]), a, cards=True)
    assert a.system == _plain(cards=True)
    assert gen["card_lines"]["summary"] == "Clear. [1]"
    assert len(gen["card_lines"]["lines"]) == 2
    assert gen["text"] == "Clear. [1] On RateMyProfessor: Clear lectures [1][2]. On Reddit: Curves [3]."
    assert gen["entity_of"] == [0, 0, 0]


def test_generate_drops_wrong_site_line():
    a = FakeAdapter("ANSWER: Clear. [1]\nREDDIT: Clear lectures [1]\nRMP: Good examples [2]")
    gen = generate("q", _one([RMP_C, RMP_C]), a, cards=True)
    assert [l["source"] for l in gen["card_lines"]["lines"]] == ["rmp"]
    assert "Clear lectures" not in gen["text"]


def test_generate_normalizes_citations_before_site_check():
    a = FakeAdapter("ANSWER: a\nRMP: x [1, 2]\nRMP: y 【1】")
    gen = generate("q", _one([RMP_C, RMP_C]), a, cards=True)
    assert gen["card_lines"]["lines"] == [{"entity": 0, "source": "rmp", "text": "x [1] [2] y [1]"}]


def test_generate_strips_the_datamark_from_card_lines():
    a = FakeAdapter(f"ANSWER: a{chat_answer.DATAMARK}b\nRMP: c{chat_answer.DATAMARK}d [1]")
    gen = generate("q", _one([RMP_C]), a, cards=True)
    assert gen["card_lines"]["summary"] == "a b"
    assert gen["card_lines"]["lines"][0]["text"] == "c d [1]"


def test_generate_unparsed_reply_is_stripped_paragraph():
    a = FakeAdapter("RMP: a [1]\nREDDIT: b [3]")
    gen = generate("q", _one([RMP_C, RMP_C, REDDIT_C]), a, cards=True)
    assert gen["card_lines"] is None
    assert gen["text"] == "On RateMyProfessor: a [1] On Reddit: b [3]"


def test_multi_entity_ids_in_prompt():
    b1 = _one([RMP_C, REDDIT_C])
    b2 = {"facts": {"kind": "professor", "name": "Sam Okafor"}, "comments": [REDDIT_C],
          "professor_slug": "sam-okafor"}
    a = FakeAdapter("ANSWER: a\nE1 RMP: b [1]\nE2 REDDIT: c [3]\nE1 REDDIT: d [3]")
    gen = generate("q", [b1, b2], a, cards=True)
    assert 'id="E1"' in a.user and 'id="E2"' in a.user
    assert gen["entity_of"] == [0, 0, 1]
    # E1 REDDIT cites entity 2's quote, so it's dropped.
    assert [(l["entity"], l["source"]) for l in gen["card_lines"]["lines"]] == [(0, "rmp"), (1, "reddit")]
    assert gen["text"] == "a Dana Whitfield, on RateMyProfessor: b [1]. Sam Okafor, on Reddit: c [3]."


# ── Task 3: cards in the question payload ──
import json
import types


def _handle(blocks, gen):
    """handle_question with fakes everywhere: blocks is what retrieval returns per entity, gen is
    what generate returns. Shaped like the Deps in chat_question.selftest()."""
    from rag import chat_question, chat_throttle
    chat_throttle._reservations["daily"].clear()
    chat_throttle._reservations["minute_tokens"].clear()
    from rag.name_catalog import build_catalog
    from rag.name_resolver import find_mentions
    hints = [b["facts"]["name"] for b in blocks]
    by_slug = {b["professor_slug"]: b for b in blocks}
    catalog = build_catalog([{"slug": b["professor_slug"], "name": b["facts"]["name"]} for b in blocks], [])

    class Deps:
        adapter = None
        num_keys = 3
        usage_alert_calls = []
        def query_fn(self, sql, params=None): return []
        def query_one_fn(self, sql, params=None): return {"c": 0}
        def cache_get_fn(self, k): return None
        def cache_set_fn(self, k, v): pass
        def keyword_search_fn(self, q): return {"comments": [{"snippet": "x"}], "professors": []}
        def gate_fn(self, q): return {"ok": True, "status": "ok", "professors_or_courses": hints,
                                      "professor_or_course": hints[0], "message": None}
        def mentions_fn(self, q, names): return find_mentions(q, names, catalog)
        def entity_block_fn(self, q, entity, corrected_from=None): return by_slug[entity.id]
        def retrieve_fn(self, q): return {}
        def generate_fn(self, q, blks): return gen
        def usage_alert_fn(self): pass
        def generate_course_list_fn(self, topic, courses): return {"text": "", "tokens_used": 0}
        def generate_course_ranking_fn(self, *a): return {"text": "", "tokens_used": 0}
        def conduct_check_fn(self, answer): return {"conduct_claim": False, "error": False, "tokens_used": 0}
        @staticmethod
        def log_fn(sql, params): pass

    payload, status = chat_question.handle_question("is she a good lecturer?", "sess-1", Deps())
    assert status == 200
    return payload


def _block(name, slug, comments, **facts):
    return {"professor_slug": slug, "entity_key": slug, "course_code": None,
            "comment_count": len(comments), "comments": comments,
            # A rating, so a block with few quotes still clears the thin-data check.
            "facts": {"kind": "professor", "name": name, "avg_rating": 3.5, **facts}}


def _gen(text, comments_by_entity, card_lines):
    sources = [c for cs in comments_by_entity for c in cs]
    return {"text": text, "tokens_used": 50, "num_sources": len(sources),
            "source_entities": [{"professor_slug": None, "course_code": None}] * len(sources),
            "sources_comments": sources,
            "entity_of": [i for i, cs in enumerate(comments_by_entity) for _ in cs],
            "card_lines": card_lines}


LONG_RMP = {"source": "rmp", "body": "Her lectures are clear and she explains concepts well. " * 3}
LONG_REDDIT = {"source": "reddit", "subreddit": "NEU", "score": 5,
               "body": "She curves the final and the homework is fair. " * 3}


def test_payload_has_cards():
    comments = [LONG_RMP, LONG_RMP, LONG_REDDIT]
    lines = [{"entity": 0, "source": "rmp", "text": "Clear lectures [1][2]"},
             {"entity": 0, "source": "reddit", "text": "Curves [3]"}]
    text = "Clear. [1] On RateMyProfessor: Clear lectures [1][2]. On Reddit: Curves [3]."
    p = _handle([_block("Dana Whitfield", "dana-whitfield", comments, avg_rating=3.9)],
                _gen(text, [comments], {"summary": "Clear. [1]", "lines": lines}))
    assert p["mode"] == "question" and p["answer"] == text
    assert p["cards"]["summary"] == "Clear. [1]"
    (card,) = p["cards"]["entities"]
    assert card["name"] == "Dana Whitfield" and card["professor_slug"] == "dana-whitfield"
    assert card["rating"] == 3.9
    assert card["says"] == [{"source": "rmp", "text": "Clear lectures [1][2]"},
                            {"source": "reddit", "text": "Curves [3]"}]
    assert card["source_ids"] == [1, 2, 3]


def test_payload_cards_facts_whitelisted():
    comments = [LONG_RMP]
    p = _handle([_block("Dana Whitfield", "dana-whitfield", comments,
                        instructor_breakdown=[{"name": "x"}], secret="do not send")],
                _gen("Clear. On RateMyProfessor: clear [1].", [comments],
                     {"summary": "Clear.", "lines": [{"entity": 0, "source": "rmp", "text": "clear [1]"}]}))
    blob = json.dumps(p["cards"])
    assert "instructor_breakdown" not in blob and "do not send" not in blob and "secret" not in blob


def test_payload_no_cards_without_card_lines():
    comments = [LONG_RMP]
    p = _handle([_block("Dana Whitfield", "dana-whitfield", comments)],
                _gen("She is clear [1].", [comments], None))
    assert p["mode"] == "question" and "cards" not in p


def test_payload_comparison_entity_without_quotes():
    c1 = [LONG_RMP, LONG_REDDIT]
    blocks = [_block("Dana Whitfield", "dana-whitfield", c1), _block("Sam Okafor", "sam-okafor", [])]
    lines = [{"entity": 0, "source": "rmp", "text": "clear [1]"}]
    p = _handle(blocks, _gen("Whitfield is rated higher. Dana Whitfield, on RateMyProfessor: clear [1].",
                             [c1, []], {"summary": "Whitfield is rated higher.", "lines": lines}))
    first, second = p["cards"]["entities"]
    assert first["source_ids"] == [1, 2] and first["says"] == [{"source": "rmp", "text": "clear [1]"}]
    assert second["name"] == "Sam Okafor" and second["source_ids"] == [] and second["says"] == []


def test_validation_failure_still_falls_back():
    comments = [LONG_RMP]
    p = _handle([_block("Dana Whitfield", "dana-whitfield", comments)],
                _gen("Clear [99].", [comments],
                     {"summary": "Clear [99].", "lines": []}))
    assert p["mode"] != "question" and "cards" not in p


# ── Final review fixes ──
def test_decorated_tag_never_lands_in_the_summary():
    got = parse_reply("ANSWER: A beats B.\n**E1** RMP: great [2]", 2)
    assert got["summary"] == "A beats B."
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "great [2]"}]
    # [2] is a Reddit quote, so the site check then drops it: nothing unchecked survives.
    assert drop_mismatched(got["lines"], ["rmp", "reddit"], [0, 0]) == []


def test_more_tag_decorations_parse():
    for line in ("1. RMP: x [1]", "[E1] RMP: x [1]", "E1 - RMP: x [1]", "__RMP:__ x [1]",
                 "# RMP: x [1]", "E1: RMP: x [1]"):
        got = parse_reply("ANSWER: a\n" + line, 1)
        assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "x [1]"}], line
    assert parse_reply("### ANSWER: a", 1)["summary"] == "a"


def test_unrecognized_site_tags_are_dropped_not_glued():
    for line in ("RMP (RateMyProfessor): x [1]", "RateMyProfessor: x [1]", "Reddit users: y [2]"):
        got = parse_reply("ANSWER: a\n" + line, 1)
        assert got["summary"] == "a" and got["lines"] == [], line
    got = parse_reply("ANSWER: a\nRMP: clear [1]\nRateMyProfessors: z [2]", 1)
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "clear [1]"}]


def test_next_entity_line_is_not_glued_onto_the_last():
    got = parse_reply("ANSWER: a\nE1 RMP: easy [1]\nE2 **RMP:** hard [3]", 2)
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "easy [1]"},
                            {"entity": 1, "source": "rmp", "text": "hard [3]"}]


def test_summary_is_the_answer_line_only():
    got = parse_reply("ANSWER: a\nsome more words [2]\nRMP: x [1]", 1)
    assert got["summary"] == "a"


def test_empty_answer_line_is_no_card():
    assert parse_reply("ANSWER:\nRMP: x [1]", 1) is None
    assert parse_reply("ANSWER: **  **\nRMP: x [1]", 1) is None


def test_zero_ratings_count_as_none():
    got = card_facts({"kind": "professor", "name": "Ann Lee", "total_reviews": 0}, "ann-lee", None)
    assert got["total_reviews"] is None


# ── Live check: gpt-oss-120b writes the answer sentence untagged on the first line ──
def test_untagged_first_line_is_the_summary():
    got = parse_reply("Yes, she is a good lecturer.\nE1 RMP: clear lectures [1][2]", 1)
    assert got == {"summary": "Yes, she is a good lecturer.",
                   "lines": [{"entity": 0, "source": "rmp", "text": "clear lectures [1][2]"}]}


def test_untagged_summary_needs_a_site_line():
    assert parse_reply("Just a paragraph about her [1].", 1) is None
    assert parse_reply("Just a paragraph [1].\nMore of it [2].", 1) is None


def test_untagged_lines_after_the_first_are_not_summary():
    got = parse_reply("Answer here.\nsecond sentence [2]\nRMP: x [1]", 1)
    assert got["summary"] == "Answer here."


def test_tag_like_first_line_is_not_the_summary():
    assert parse_reply("Reddit users: she curves [2]\nRMP: x [1]", 1) is None
    assert parse_reply("NOTE: none\nRMP: x [1]", 1) is None


def test_answer_tag_wins_over_an_untagged_line():
    got = parse_reply("Sure, here you go.\nANSWER: real answer\nRMP: x [1]", 1)
    assert got["summary"] == "real answer"


def test_live_reply_two_professors_parses():
    raw = ("Whitfield generally receives higher overall ratings (3.9 vs 3.4) for CS 3500.  \n"
           "E1 RMP: students say her lectures are clear, exams are tough [1][2][3]  \n"
           "E2 REDDIT: students say his lectures move fast and office hours are useful [4][5][6]")
    got = parse_reply(raw, 2)
    assert got["summary"] == "Whitfield generally receives higher overall ratings (3.9 vs 3.4) for CS 3500."
    kept = drop_mismatched(got["lines"], ["rmp"] * 3 + ["reddit"] * 3, [0, 0, 0, 1, 1, 1])
    assert [(l["entity"], l["source"]) for l in kept] == [(0, "rmp"), (1, "reddit")]


def test_tool_style_citations_become_plain():
    from rag.chat_answer import _normalize_citations
    assert _normalize_citations("helpful on Piazza【1†L1】【2†L3-L4】") == "helpful on Piazza[1][2]"
    assert _normalize_citations("x [3†source]") == "x [3]"


# ── Review fixes: the untagged answer line, markdown, token budget, paragraph labels ──
def test_text_under_a_dropped_tag_is_not_the_summary():
    assert parse_reply("RMP (RateMyProfessor):\nlectures are clear [3]\nREDDIT: curves [3]", 1) is None
    assert parse_reply("NOTE: mixed\nshe is tough [1]\nRMP: tough [1]", 1) is None
    # A line that reads like an answer is still not one when a dropped tag came first.
    assert parse_reply("NOTE: mixed\nShe is tough but she grades fairly [1].\nRMP: tough [1]", 1) is None
    got = parse_reply("Yes, she is good.\nE1 RMP: clear [1][2]", 1)
    assert got["summary"] == "Yes, she is good."


def test_untagged_heading_is_not_the_summary():
    assert parse_reply("**Dana Whitfield**\nRMP: x [1]", 1) is None
    assert parse_reply("Here's what students say\nRMP: x [1]", 1) is None
    assert parse_reply("### Dana Whitfield\nRMP: x [1]", 1) is None
    assert parse_reply("Here is a summary of what students say about her:\nRMP: x [1]", 1) is None
    # Only the first line may be the untagged answer, so a rejected heading doesn't hand the
    # job to the line after it.
    assert parse_reply("**Dana Whitfield**\nShe is a clear lecturer.\nRMP: x [1]", 1) is None
    got = parse_reply("Whitfield is rated higher (3.9 vs 3.4) for CS 3500.\nE1 RMP: x [1]", 2)
    assert got["summary"] == "Whitfield is rated higher (3.9 vs 3.4) for CS 3500."
    got = parse_reply("**Yes, she is a good lecturer.**\nRMP: x [1]", 1)
    assert got["summary"] == "Yes, she is a good lecturer."
    got = parse_reply("Yes, students find her clear [1]\nRMP: x [1]", 1)     # six words
    assert got["summary"] == "Yes, students find her clear [1]"
    got = parse_reply("Yes, she is clear. [1][2]\nRMP: x [1]", 1)           # cites after the stop
    assert got["summary"] == "Yes, she is clear. [1][2]"


def test_markdown_markers_are_trimmed_from_card_text():
    got = parse_reply("ANSWER: **Yes, she is good.**\nRMP: **clear [1]**", 1)
    assert got["summary"] == "Yes, she is good."
    assert got["lines"] == [{"entity": 0, "source": "rmp", "text": "clear [1]"}]
    got = parse_reply("ANSWER: a\nREDDIT: __curves [2]__\n  _and is fair [3]_", 1)
    assert got["lines"][0]["text"] == "curves [2] and is fair [3]"


class _BudgetAdapter:
    def __init__(self):
        self.max_tokens = None

    def synthesize(self, system, user, max_tokens=250):
        self.max_tokens = max_tokens
        return {"text": "ANSWER: a\nRMP: b [1]", "tokens_used": 1}


def test_single_entity_cards_get_a_larger_token_budget():
    assert chat_answer.CARDS_SINGLE_MAX_TOKENS == 350
    a = _BudgetAdapter()
    generate("q", _one([RMP_C]), a, cards=True)
    assert a.max_tokens == 350
    generate("q", _one([RMP_C]), a, cards=False)
    assert a.max_tokens == 250
    two = [_one([RMP_C]), {"facts": {"kind": "professor", "name": "Sam Okafor"},
                           "comments": [REDDIT_C], "professor_slug": "sam-okafor"}]
    # A comparison card gets a one-entity card budget per entity (PR 221 re-review: at 220
    # each, the second professor's lines were cut off).
    generate("q", two, a, cards=True)
    assert a.max_tokens == 700
    generate("q", two, a, cards=False)
    assert a.max_tokens == 440


def test_paragraph_fallback_keeps_site_labels():
    assert strip_tags("Whitfield is good.\nRMP: clear [1]\nREDDIT: curves [3]") == (
        "Whitfield is good. On RateMyProfessor: clear [1] On Reddit: curves [3]")
    assert strip_tags("ANSWER: a\nE2 RMP: b [1]") == "a E2 on RateMyProfessor: b [1]"
    names = ["Dana Whitfield", "Sam Okafor"]
    assert strip_tags("E1 RMP: b [1]\nE2 REDDIT: c [3]", names) == (
        "Dana Whitfield, on RateMyProfessor: b [1] Sam Okafor, on Reddit: c [3]")
    assert strip_tags("E1 RMP: b [1]", ["Dana Whitfield"]) == "On RateMyProfessor: b [1]"


def test_generate_paragraph_fallback_names_the_entities():
    b2 = {"facts": {"kind": "professor", "name": "Sam Okafor"}, "comments": [REDDIT_C],
          "professor_slug": "sam-okafor"}
    a = FakeAdapter("E1 RMP: b [1]\nE2 REDDIT: c [2]")
    gen = generate("q", [_one([RMP_C]), b2], a, cards=True)
    assert gen["card_lines"] is None
    assert gen["text"] == "Dana Whitfield, on RateMyProfessor: b [1] Sam Okafor, on Reddit: c [2]"


def test_paragraph_fallback_drops_lines_it_cannot_credit():
    names = ["Dana Whitfield", "Sam Okafor"]
    # [1] is an RMP quote about entity 0; [2] a Reddit quote about entity 1.
    check = {"source_of": ["rmp", "reddit"], "entity_of": [0, 1]}
    # Wrong site: never labeled "On Reddit:".
    assert strip_tags("REDDIT: clear [1]\nRMP: fair [1]", ["Dana Whitfield"],
                      source_of=["rmp"], entity_of=[0]) == "On RateMyProfessor: fair [1]"
    # Wrong entity, no citation, unknown entity id: dropped too.
    assert strip_tags("E1 REDDIT: fast [2]\nE2 REDDIT: fast [2]\nE1 RMP: no cite\nE3 RMP: x [1]",
                      names, **check) == "Sam Okafor, on Reddit: fast [2]"
    assert strip_tags("E2 RMP: tough [1]", ["Dana Whitfield"], source_of=["rmp"], entity_of=[0]) == ""
    # Untagged text is kept as it was.
    assert strip_tags("She is good.\nREDDIT: fast [1]", ["Dana Whitfield"],
                      source_of=["rmp"], entity_of=[0]) == "She is good."


def test_generate_paragraph_fallback_drops_wrong_site_line():
    a = FakeAdapter("REDDIT: clear [1]\nRMP: fair [2]")
    gen = generate("q", _one([RMP_C, RMP_C]), a, cards=True)
    assert gen["card_lines"] is None
    assert gen["text"] == "On RateMyProfessor: fair [2]"


def test_heading_markup_needs_a_sentence_end():
    assert parse_reply("## Summary of Student Feedback for Dana Whitfield\nRMP: x [1]", 1) is None
    assert parse_reply("**Summary of Student Feedback for Dana Whitfield**\nRMP: x [1]", 1) is None
    got = parse_reply("Yes, she's great [1]\nRMP: x [1]", 1)        # ends in a citation
    assert got["summary"] == "Yes, she's great [1]"


def test_inner_emphasis_and_bullets_are_removed():
    got = parse_reply("*Yes*, she is a good lecturer.\nRMP: **clear** lectures [1]", 1)
    assert got["summary"] == "Yes, she is a good lecturer."
    assert got["lines"][0]["text"] == "clear lectures [1]"
    assert parse_reply("- Yes, she is a good lecturer.\nRMP: x [1]", 1)["summary"] == (
        "Yes, she is a good lecturer.")
    assert parse_reply("1. Yes, she is good.\nRMP: x [1]", 1)["summary"] == "Yes, she is good."
    # Snake-case and lone asterisks aren't emphasis.
    assert parse_reply("ANSWER: a\nRMP: uses my_var_name and 5 * 3 [1]", 1)["lines"][0]["text"] == (
        "uses my_var_name and 5 * 3 [1]")


def test_labeled_paragraph_passes_validation():
    from rag.chat_validate import validate_output, conduct_check
    text = strip_tags("Whitfield is good.\nRMP: clear [1]\nREDDIT: curves [3]")
    assert validate_output(text, {"comment_count": 3})["ok"] is True
    seen = []
    ok, _ = conduct_check(text, lambda t: seen.append(t) or
                          {"conduct_claim": False, "error": False, "tokens_used": 0})
    assert ok["ok"] is True and seen == [text]


# ── Site attribution in the answer text (PR 221 review: "Several Reddit users…" citing RMP) ──
from rag.chat_validate import validate_output, misattributed


def _ok(text, source_of):
    return validate_output(text, {"comment_count": len(source_of), "source_of": source_of})["ok"]


def test_site_named_before_a_citation_must_match_it():
    assert misattributed("Several Reddit users say she is clear [1].", ["rmp"])
    assert misattributed("RateMyProfessor reviews say he curves [1].", ["reddit"])
    assert misattributed("Posters on r/NEU call her fair [1].", ["rmp"])
    assert misattributed("RMP reviewers say she is clear [1][2].", ["rmp", "reddit"])
    assert not misattributed("Several Reddit users say she curves [1].", ["reddit"])
    assert not misattributed("Some RateMyProfessors reviews call her fair [1].", ["rmp"])


def test_site_named_after_the_last_citation_must_match_it():
    assert misattributed("She is clear [1], according to Reddit.", ["rmp"])
    assert not misattributed("She is clear [1], according to Reddit.", ["reddit"])


def test_neutral_and_mixed_wording_passes():
    assert not misattributed("Students find her clear [1].", ["rmp"])
    assert not misattributed("Reddit and RMP reviewers both say she is clear [1][2].", ["rmp", "reddit"])
    assert not misattributed("She is clear [1], and Reddit users say she curves [2].", ["rmp", "reddit"])
    # A site word covers only the citations right after it, not a later group.
    assert not misattributed("Reddit users say she curves [2], while exams are hard [1].", ["rmp", "reddit"])
    # Unknown sources and out-of-range citations are left to the other checks.
    assert not misattributed("Reddit users say so [1] [7].", ["student comment"])


def test_card_and_paragraph_labels_pass():
    assert not misattributed(
        "Clear. [1] On RateMyProfessor: Clear lectures [1][2]. On Reddit: Curves [3].",
        ["rmp", "rmp", "reddit"])
    assert not misattributed(
        "Whitfield is good. On RateMyProfessor: clear [1] On Reddit: curves [3]",
        ["rmp", "rmp", "reddit"])
    assert not misattributed("a Dana Whitfield, on RateMyProfessor: b [1]. Sam Okafor, on Reddit: c [3].",
                             ["rmp", "reddit", "reddit"])


def test_validate_output_fails_a_misattributed_answer():
    assert not _ok("Several Reddit users say she is clear [1].", ["rmp"])
    assert _ok("Several Reddit users say she curves [1].", ["reddit"])
    # Without source_of the check is skipped, as before.
    assert validate_output("Several Reddit users say she is clear [1].", {"comment_count": 1})["ok"]


def test_misattributed_card_summary_falls_back():
    comments = [LONG_RMP, LONG_REDDIT]
    lines = [{"entity": 0, "source": "rmp", "text": "clear [1]"}]
    summary = "Reddit users love her lectures [1]."
    p = _handle([_block("Dana Whitfield", "dana-whitfield", comments)],
                _gen(f"{summary} On RateMyProfessor: clear [1].", [comments],
                     {"summary": summary, "lines": lines}))
    assert p["mode"] != "question" and "cards" not in p


def test_site_word_covers_only_its_own_clause():
    for text in ("On Reddit she is called tough, but her lectures are clear [1].",
                 "Reddit users say she is tough; her lectures are clear [1].",
                 "Reddit is mixed while her lectures are clear [1].",
                 "Reddit users complain, although reviewers find her clear [1]."):
        assert not misattributed(text, ["rmp"]), text
    # A site named after the citation, past a clause break, isn't its attribution either.
    assert not misattributed("Her lectures are clear [1], but Reddit disagrees.", ["rmp"])
    # A site named in the citation's own clause still counts.
    assert misattributed("RMP is mixed, but Reddit users find her clear [1].", ["rmp"])


def test_subreddit_names_reddit():
    assert misattributed("Students on the NEU subreddit say she is clear [1].", ["rmp"])
    assert not misattributed("Students on the NEU subreddit say she is clear [1].", ["reddit"])


def test_a_clause_naming_both_sites_fits_a_quote_from_either():
    # PR 221 re-review: the two site names were too far apart to count as one mention, so
    # only the last one was checked and a correct answer was thrown away.
    text = "Reddit commenters as well as RateMyProfessor reviewers say she is clear [1][2]."
    assert not misattributed(text, ["reddit", "rmp"])
    assert not misattributed(text, ["rmp", "reddit"])
    assert _ok(text, ["reddit", "rmp"])
    # Still fails when neither named site is the quote's.
    assert misattributed("Reddit commenters and r/NEU posters say she is clear [1].", ["rmp"])



# ── A reply that hit max_tokens (PR 221 re-review: a card ending "[1][2][") ──
import pytest
from rag.llm_adapter import LLMUnavailable


class _CutOffAdapter:
    def __init__(self, reply, truncated=True):
        self.reply, self.truncated = reply, truncated

    def synthesize(self, system, user, max_tokens=250):
        return {"text": self.reply, "tokens_used": 5, "truncated": self.truncated}


TWO = [_one([RMP_C]), {"facts": {"kind": "professor", "name": "Sam Okafor"},
                       "comments": [REDDIT_C], "professor_slug": "sam-okafor"}]


def test_a_cut_off_card_drops_its_unfinished_last_line():
    reply = "ANSWER: Both are fair.\nE1 RMP: clear lectures [1]\nE2 REDDIT: curves the final [2]["
    got = generate("compare", TWO, _CutOffAdapter(reply), cards=True)
    assert got["card_lines"]["lines"] == [{"entity": 0, "source": "rmp", "text": "clear lectures [1]"}]
    assert "[2][" not in got["text"] and not got["text"].rstrip().endswith("[")
    # The same reply, finished normally, keeps every line.
    whole = generate("compare", TWO, _CutOffAdapter(reply.replace("[2][", "[2]"), False), cards=True)
    assert len(whole["card_lines"]["lines"]) == 2


def test_a_cut_off_paragraph_ends_at_its_last_full_sentence():
    reply = "She is clear [1]. Students on Reddit say she curves the fin"
    got = generate("q", _one([RMP_C, REDDIT_C]), _CutOffAdapter(reply), cards=False)
    assert got["text"] == "She is clear [1]."
    got = generate("q", _one([RMP_C, REDDIT_C]), _CutOffAdapter("She is clear. [1] And [2]["), cards=False)
    assert got["text"] == "She is clear. [1]"


def test_a_reply_cut_off_before_any_full_line_is_an_llm_error():
    with pytest.raises(LLMUnavailable):
        generate("q", _one([RMP_C]), _CutOffAdapter("She is cle"), cards=False)
    with pytest.raises(LLMUnavailable):
        generate("q", _one([RMP_C]), _CutOffAdapter("ANSWER: She is cle"), cards=True)


def test_a_reply_cut_off_before_any_full_line_carries_its_billed_tokens():
    with pytest.raises(LLMUnavailable) as err:
        generate("q", _one([RMP_C]), _CutOffAdapter("She is cle"), cards=False)
    assert err.value.tokens_used == 5


def test_cut_off_trimming_skips_abbreviations_and_keeps_a_cited_claim():
    from rag.chat_answer import _drop_cut_off_tail as trim
    # "Dr." and an initial don't end a sentence.
    assert trim("Students like her. Reddit users compare her to Dr. Smith and say she is cle",
                False) == "Students like her."
    assert trim("Ask J. Smith about it. Then the lab and", False) == "Ask J. Smith about it."
    # No full sentence: keep up to the last complete citation group.
    assert trim("She is clear [1][2] and Reddit says she cu", False) == "She is clear [1][2]"
    assert trim("She is clear [1][2][", False) == "She is clear [1][2]"
    assert trim("She is cle", False) == ""


def test_course_list_and_ranking_replies_are_trimmed_when_cut_off():
    from rag.chat_answer import generate_course_list, generate_course_ranking
    courses = [{"code": "CS3500", "name": "Object-Oriented Design", "rating": 4.1,
                "value": 4.1, "responses": 30}]
    reply = "CS3500 is the best match. CS4500 is also clo"
    assert generate_course_list("design", courses, _CutOffAdapter(reply))["text"] == \
        "CS3500 is the best match."
    assert generate_course_ranking("CS", "rating", "desc", courses, _CutOffAdapter(reply))["text"] == \
        "CS3500 is the best match."
    with pytest.raises(LLMUnavailable):
        generate_course_list("design", courses, _CutOffAdapter("CS3500 is the be"))
    # A reply that finished keeps every word.
    whole = "CS3500 is the best match"
    assert generate_course_list("design", courses, _CutOffAdapter(whole, False))["text"] == whole


def test_a_site_with_its_own_verb_does_not_speak_for_the_citation():
    # Review finding: counting every site in the clause let this misattribution through.
    assert misattributed("RMP reviewers praise her and Reddit says she is clear [1].", ["rmp"])
    assert not misattributed("RMP reviewers praise her and Reddit says she is clear [1].", ["reddit"])
    # Sites joined as one subject still fit a quote from either.
    for text in ("Reddit commenters as well as RateMyProfessor reviewers say she is clear [1][2].",
                 "Reddit users and RMP reviewers both say she is clear [1][2].",
                 "Students on both Reddit and RateMyProfessors say she is clear [1][2].",
                 "Reddit / RMP posters say she is clear [1][2]."):
        assert not misattributed(text, ["reddit", "rmp"]), text


def test_sites_joined_across_a_preposition_or_possessive_fit_either_quote():
    # Re-review finding: "on Reddit and on RMP" and possessives were rejected as wrong-site.
    for text in ("Students on Reddit and on RateMyProfessor say she is clear [1][2].",
                 "Reddit's users and RMP's reviewers say she is clear [1][2].",
                 "Reddit users and also RMP reviewers say she is clear [1][2]."):
        assert not misattributed(text, ["reddit", "rmp"]), text
    assert misattributed("RMP reviewers praise her and Reddit says she is clear [1].", ["rmp"])


def test_trimming_keeps_a_sentence_ending_in_a_grade_and_skips_a_cut_decimal():
    from rag.chat_answer import _drop_cut_off_tail as trim
    assert trim("Exams are fair [1]. Most students got an A. Reddit says she cu", False) == \
        "Exams are fair [1]. Most students got an A."
    assert trim("Do Part B. Then the lab and", False) == "Do Part B."
    assert trim("She came first. Then the lab and", False) == "She came first."
    # "…at 4." at the very end is a number cut off, not a sentence end.
    assert trim("Rated 4.5/5 overall. Then 3.", False) == "Rated 4.5/5 overall."


def test_a_cut_off_course_reply_keeps_its_last_full_clause():
    from rag.chat_answer import generate_course_ranking
    courses = [{"code": "CS3500", "name": "OOD", "value": 4.6, "responses": 30}]
    reply = "CS3500 is the highest rated at 4.6/5, followed by CS4500 at 4.4/5 and CS2510 at 4."
    got = generate_course_ranking("CS", "rating", "desc", courses, _CutOffAdapter(reply))
    assert got["text"] == "CS3500 is the highest rated at 4.6/5."
    # Paragraph answers don't take the clause fallback.
    from rag.chat_answer import _drop_cut_off_tail as trim
    assert trim("She is clear, and Reddit says she cu", False) == ""
