def test_chat_answer_selftest_passes():
    """chat_answer's prompt and parsing checks live in its selftest, which nothing ran: it
    failed from 47ff53cb until the third review on #308 caught it."""
    from rag import chat_answer
    assert chat_answer.selftest() == 0
