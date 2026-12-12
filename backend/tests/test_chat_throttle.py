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
