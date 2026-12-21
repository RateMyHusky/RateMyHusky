"""batch_reads.replaying: the reads run against one batch's answers, or not at all."""

import batch_reads


def read_a(q):
    return q("SELECT a WHERE x = %s", ("1",))


def read_b(q):
    return len(q("SELECT b", None))


def test_each_read_gets_the_rows_of_its_own_query():
    asked = []

    def batch(calls):
        asked.append(calls)
        return [[{"a": 1}], [{"b": 1}, {"b": 2}]]

    assert batch_reads.replaying([read_a, read_b], batch) == [[{"a": 1}], 2]
    assert asked == [[("SELECT a WHERE x = %s", ("1",)), ("SELECT b", None)]]   # one batch, in read order


def test_a_query_two_reads_share_is_asked_once():
    asked = []

    def batch(calls):
        asked.append(calls)
        return [[{"a": 1}]]

    assert batch_reads.replaying([read_a, read_a], batch) == [[{"a": 1}], [{"a": 1}]]
    assert len(asked[0]) == 1


def test_a_dependent_query_is_answered_when_it_is_listed_as_a_read_of_its_own():
    def history(q):
        courses = q("SELECT courses", None)
        return courses, (q("SELECT term", None) if courses else None)   # only asked once there are courses

    def term(q):
        return q("SELECT term", None)

    out = batch_reads.replaying([history, term], lambda calls: [[{"c": 1}], [{"t": 1}]])
    assert out[0] == ([{"c": 1}], [{"t": 1}])


def test_a_batch_that_fails_gives_none_so_the_caller_reads_one_by_one():
    def boom(calls):
        raise RuntimeError("statement timeout")

    assert batch_reads.replaying([read_a], boom) is None


def test_a_read_that_fails_while_recording_gives_none():
    def broken(q):
        raise ValueError("bad")

    assert batch_reads.replaying([broken], lambda calls: []) is None


def test_a_query_nobody_recorded_raises_instead_of_answering_wrongly():
    def read(q):
        rows = q("SELECT first", None)
        return q("SELECT second", None) if rows else None   # recording sees no rows, so never records this

    import pytest
    with pytest.raises(KeyError):
        batch_reads.replaying([read], lambda calls: [[{"x": 1}]])
