def test_chat_throttle_selftest_passes():
    """The budget, per-account cap and minute-guard checks live in the module's selftest."""
    from rag import chat_throttle
    try:
        assert chat_throttle.selftest() == 0
    finally:
        chat_throttle._reservations["daily"].clear()
        chat_throttle._reservations["minute_tokens"].clear()
