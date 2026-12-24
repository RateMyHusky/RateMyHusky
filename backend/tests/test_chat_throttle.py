def test_chat_throttle_selftest_passes():
    """The budget, per-account cap and minute-guard checks live in the module's selftest.
    Its minute checks assume nothing is in flight, so in-flight reservations an earlier test
    left behind (they live 30s) are cleared first, and this test's own after."""
    from rag import chat_throttle

    def clear():
        chat_throttle._reservations["daily"].clear()
        chat_throttle._reservations["minute_tokens"].clear()

    clear()
    try:
        assert chat_throttle.selftest() == 0
    finally:
        clear()


def test_chat_throttle_selftest_passes_after_a_leftover_reservation():
    from rag import chat_throttle
    chat_throttle._reservations["minute_tokens"].append((float("inf"), chat_throttle.EST_TOKENS_PER_Q))
    test_chat_throttle_selftest_passes()


def test_the_minute_estimate_was_sized_for_the_classifier_prompt_in_use():
    """EST_TOKENS_PER_Q covers the classifier prompt as it was when last sized. A longer
    prompt makes every question cost more than it reserves, so the minute guard admits more
    than a key's TPM; grow EST_TOKENS_PER_Q (and EST_SIZED_FOR_CLASSIFY_PROMPT) with it."""
    from rag import chat_throttle
    from rag.llm_adapter import _CLASSIFY_PROMPT
    prompt_tokens = len(_CLASSIFY_PROMPT.format(text="")) // 4
    assert prompt_tokens <= chat_throttle.EST_SIZED_FOR_CLASSIFY_PROMPT, (
        f"classifier prompt is ~{prompt_tokens} tokens; EST_TOKENS_PER_Q was sized for "
        f"{chat_throttle.EST_SIZED_FOR_CLASSIFY_PROMPT}")


def test_the_minute_estimate_was_sized_for_the_cards_prompt_in_use():
    """The same for the answer-card prompt (cards are on by default) a plain one-professor
    question gets."""
    from rag import chat_throttle
    from rag.chat_answer import system_prompt
    prompt_tokens = len(system_prompt(True, multi=False, previous=False, ranking=False,
                                      follow_up=False, no_comments=False)) // 4
    assert prompt_tokens <= chat_throttle.EST_SIZED_FOR_CARDS_PROMPT, (
        f"cards prompt is ~{prompt_tokens} tokens; EST_TOKENS_PER_Q was sized for "
        f"{chat_throttle.EST_SIZED_FOR_CARDS_PROMPT}")


def test_the_follow_up_estimate_was_sized_for_the_follow_up_prompt_in_use():
    """A follow-up reserves EST_FOLLOW_UP_EXTRA more, sized for the prompt with rules 9 and 11
    (review on #308). It fails if those rules grow without the estimate following them."""
    from rag import chat_throttle
    from rag.chat_answer import system_prompt
    prompt_tokens = len(system_prompt(True, multi=False, previous=True, ranking=False,
                                      follow_up=True, no_comments=False)) // 4
    assert prompt_tokens <= chat_throttle.EST_SIZED_FOR_FOLLOW_UP_PROMPT, (
        f"follow-up cards prompt is ~{prompt_tokens} tokens; EST_FOLLOW_UP_EXTRA was sized for "
        f"{chat_throttle.EST_SIZED_FOR_FOLLOW_UP_PROMPT}")
    assert chat_throttle.est_tokens_for(True) == chat_throttle.EST_TOKENS_PER_Q + chat_throttle.EST_FOLLOW_UP_EXTRA
    assert chat_throttle.est_tokens_for(False) == chat_throttle.EST_TOKENS_PER_Q


def test_the_ranking_rule_goes_only_with_a_ranking_question():
    """A course with an instructor breakdown got rule 10 for any question ("is CS3500 hard?"),
    which the plain-prompt estimate doesn't cover (review on #308)."""
    from rag.chat_answer import FOLLOW_UP_NOTE, _RULE_RANKING, generate
    seen = []

    class Adapter:
        def synthesize(self, system, user, max_tokens=250):
            seen.append(system)
            return {"text": "ANSWER: Students say it is hard [1].", "tokens_used": 10}

    facts = {"kind": "course", "code": "CS3500", "name": "OOD",
             "instructor_breakdown": [{"name": "John Smith", "avg_rating": 4.1, "num_ratings": 20}]}
    block = {"facts": facts, "comments": [{"source": "rmp", "body": "Hard but fair."}]}
    for q in ("is CS3500 hard?", "who is the best professor for CS3500?", "who should I take for CS3500?",
              f"is it hard?{FOLLOW_UP_NOTE}\"who is the best professor for CS3500\", which only says who or what it is about.)"):
        generate(q, block, Adapter(), cards=True)
    assert [(_RULE_RANKING in s) for s in seen] == [False, True, True, False]


def test_classifier_budget_keeps_room_for_a_whole_question():
    """A question needs two gpt-oss-20b requests (classifier and conduct check), so the check
    trips once fewer than two are left under 100 a key minus the review agent's share."""
    from rag import chat_throttle
    assert chat_throttle.classifier_budget(4) == 400 - chat_throttle.AGENT_DAILY_REQUESTS
    budget = chat_throttle.classifier_budget(1)
    used = lambda n: (lambda sql, params=None: {"c": n})
    chat_throttle._reservations["classifier"].clear()
    try:
        assert chat_throttle.classifier_budget_hit(used(budget - 2), 1) is False
        chat_throttle.release_reservation("classifier", 2)
        assert chat_throttle.classifier_budget_hit(used(budget - 1), 1) is True
        assert chat_throttle.classifier_budget_hit(lambda sql, params=None: None, 1) is False
    finally:
        chat_throttle._reservations["classifier"].clear()


def test_questions_in_flight_count_toward_the_classifier_budget():
    """Room for one more question: of two racing for it, only one passes, since a question
    isn't in ask_log until it finishes. Once its row is logged and released, the next passes."""
    import threading
    from rag import chat_throttle
    budget = chat_throttle.classifier_budget(1)
    last_slot = lambda sql, params=None: {"c": budget - 2}
    chat_throttle._reservations["classifier"].clear()
    try:
        results, barrier = [], threading.Barrier(2)

        def ask():
            barrier.wait()
            results.append(chat_throttle.classifier_budget_hit(last_slot, 1))
        threads = [threading.Thread(target=ask) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(results) == [False, True]
        chat_throttle.release_reservation("classifier", 2)
        assert chat_throttle.classifier_budget_hit(last_slot, 1) is False
    finally:
        chat_throttle._reservations["classifier"].clear()


def test_the_agent_share_matches_the_agent_cap():
    """AGENT_DAILY_REQUESTS is review_agent.MAX_CALLS a run over review-digest.yml's two runs."""
    import review_agent
    from rag import chat_throttle
    assert chat_throttle.AGENT_DAILY_REQUESTS == 2 * review_agent.MAX_CALLS
