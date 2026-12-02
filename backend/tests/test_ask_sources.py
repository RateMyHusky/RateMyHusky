"""What Ask shows about its sources: each quote names the site it came from, and a long
quote ends at a word with an ellipsis instead of mid-word."""
from rag.chat_answer import SYSTEM_PROMPT, build_user_message, build_multi_user_message
from rag.chat_search import clip_snippet

RMP = {"source": "rmp", "body": "Clear lectures and fair exams."}
REDDIT = {"source": "reddit", "subreddit": "NEU", "score": 4, "body": "Curves generously."}


def test_comments_are_not_all_presented_as_reddit():
    # Every comment sat inside <reddit_comments> under a "Reddit answer assistant" told to
    # write "some students on Reddit said", so RMP reviews came back as Reddit users.
    for msg in (build_user_message("is Guha good?", {"name": "Guha"}, [RMP, REDDIT]),
                build_multi_user_message("q", [{"facts": {"name": "Guha"}, "comments": [RMP, REDDIT]}])):
        assert "reddit_comments" not in msg
        assert "<student_comments>" in msg and "</student_comments>" in msg
        assert "(RateMyProfessor review)" in msg and "(r/NEU, 4 upvotes)" in msg
    assert "reddit_comments" not in SYSTEM_PROMPT and "<student_comments>" in SYSTEM_PROMPT
    assert "Reddit answer assistant" not in SYSTEM_PROMPT


def test_prompt_says_to_attribute_each_comment_to_its_own_source():
    assert "(RateMyProfessor review)" in SYSTEM_PROMPT and "(r/" in SYSTEM_PROMPT
    assert "Never call a RateMyProfessor review a Reddit post" in SYSTEM_PROMPT


def test_short_quote_is_unchanged():
    assert clip_snippet("Fair grader.", 200) == "Fair grader."
    assert clip_snippet("", 200) == "" and clip_snippet(None, 200) == ""


def test_long_quote_ends_at_a_word_with_an_ellipsis():
    body = "She explains recursion clearly and her office hours are really helpful " * 5
    got = clip_snippet(body, 60)
    assert got.endswith("…") and len(got) <= 61
    assert body.startswith(got[:-1])
    assert body[len(got) - 1] == " "                   # cut where a word ended
    assert not got[:-1].endswith((" ", ",", "."))


def test_quote_without_spaces_is_cut_at_the_limit():
    assert clip_snippet("x" * 300, 200) == "x" * 200 + "…"


def test_quote_broken_across_lines_ends_at_a_line_break():
    body = "pros:\n" + "\n".join(["lectures", "office", "curves", "feedback"] * 10)
    got = clip_snippet(body, 63)                       # body[63] is inside "feedback"
    assert got.endswith("…") and body.startswith(got[:-1])
    assert got[:-1].endswith("curves")                 # cut at the line break before it
