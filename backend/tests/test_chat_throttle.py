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
