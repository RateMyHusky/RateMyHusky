"""Unit tests for the review_ratings CLI, using a recording fake cursor."""

import pytest

import review_ratings as rr

PENDING = {"id": "p1", "name": "Jane Doe", "name_key": "jane doe",
           "department": "Computer Science", "status": "pending"}


class FakeCursor:
    """Records execute(sql, params); fetchone/fetchall serve the first canned
    result whose key is a substring of the SQL (an empty list when none match)."""

    def __init__(self, canned=None):
        self.canned = canned or {}
        self.calls = []
        self._rows = []
        self.rowcount = 0

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        self._rows = next((rows for key, rows in self.canned.items() if key in sql), [])

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def statements(self, prefix):
        return [(s, p) for s, p in self.calls if s.lstrip().startswith(prefix)]


def index_of(cur, fragment):
    return next(i for i, (sql, _) in enumerate(cur.calls) if fragment in sql)


def test_approve_professor_inserts_survey_origin_and_moves_ratings():
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING],
                      "ORDER BY slug": [{"slug": "john-doe"}]})
    summary = rr.approve_professor(cur, "p1")
    (sql, params), = cur.statements("INSERT INTO professors")
    assert "'survey'" in sql
    assert params[:4] == ("jane-doe", "Jane Doe", "jane doe", "Computer Science")
    (sql, params), _ = cur.statements("UPDATE survey_ratings")
    assert "professor_slug = %s" in sql and "pending_professor_id = NULL" in sql
    assert params == ("jane-doe", "p1")
    (sql, params), = cur.statements("UPDATE survey_pending_professors")
    assert "status = 'approved'" in sql and params == ("jane-doe", "p1")
    assert "jane-doe" in summary


def test_approve_professor_tidies_the_name_but_not_the_slug_or_key():
    pending = {**PENDING, "name": "JANE DOE", "name_key": "jane doe"}
    cur = FakeCursor({"FROM survey_pending_professors": [pending],
                      "ORDER BY slug": [{"slug": "john-doe"}]})
    rr.approve_professor(cur, "p1")
    (_, params), = cur.statements("INSERT INTO professors")
    assert params[:3] == ("jane-doe", "Jane Doe", "jane doe")


def test_approve_professor_twice_raises():
    cur = FakeCursor({"FROM survey_pending_professors": [dict(PENDING, status="approved")]})
    with pytest.raises(rr.ReviewError):
        rr.approve_professor(cur, "p1")
    assert not cur.statements("INSERT") and not cur.statements("UPDATE")


def test_approve_professor_refuses_an_existing_name_key():
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING],
                      "WHERE name_key": [{"slug": "jane-doe"}]})
    with pytest.raises(rr.ReviewError, match="jane-doe"):
        rr.approve_professor(cur, "p1")
    assert not cur.statements("INSERT")


def test_approve_professor_strips_control_characters_from_the_name():
    evil = dict(PENDING, name="Jane[2J Doe")
    cur = FakeCursor({"FROM survey_pending_professors": [evil],
                      "ORDER BY slug": [{"slug": "john-doe"}]})
    assert "" not in rr.approve_professor(cur, "p1")
    cur = FakeCursor({"FROM survey_pending_professors": [evil],
                      "WHERE name_key": [{"slug": "jane-doe"}]})
    with pytest.raises(rr.ReviewError) as e:
        rr.approve_professor(cur, "p1")
    assert "" not in str(e.value)


def test_approve_course_strips_control_characters_from_the_code():
    row = {"id": "c1", "code": "CS[2J1", "name": "X", "status": "pending"}
    cur = FakeCursor({"FROM survey_pending_courses": [row]})
    assert "" not in rr.approve_course(cur, "c1")


@pytest.mark.parametrize("slug", ["Jane-Doe", "jane doe", "jane--doe", "-jane", "jane-", "jane/doe", ""])
def test_approve_professor_rejects_a_malformed_slug(slug):
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING]})
    with pytest.raises(rr.ReviewError, match="slug"):
        rr.approve_professor(cur, "p1", slug)
    assert not cur.statements("INSERT")


def test_merge_keeps_the_newest_rating_per_device_and_course():
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING],
                      "SELECT 1 FROM professors": [{"?column?": 1}]})
    rr.merge_professor(cur, "p1", "jane-doe")
    delete = index_of(cur, "DELETE FROM survey_ratings")
    move = index_of(cur, "UPDATE survey_ratings")
    assert delete < move
    sql = cur.calls[delete][0]
    assert "IS NOT DISTINCT FROM" in sql and "d.updated_at" in sql
    assert "status = 'merged'" in cur.calls[index_of(cur, "UPDATE survey_pending_professors")][0]


def test_merge_into_an_unknown_slug_raises():
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING]})
    with pytest.raises(rr.ReviewError):
        rr.merge_professor(cur, "p1", "nobody")
    assert not cur.statements("DELETE") and not cur.statements("UPDATE")


def test_reject_professor_deletes_only_its_ratings():
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING]})
    rr.reject_professor(cur, "p1")
    (sql, params), = cur.statements("DELETE")
    assert sql.split("WHERE")[1].strip() == "pending_professor_id = %s"
    assert params == ("p1",)
    assert "status = 'rejected'" in cur.statements("UPDATE")[0][0]


def test_approve_course_moves_ratings_onto_the_pending_code():
    course = {"id": "c1", "code": "CS9999", "name": "Topics", "status": "pending"}
    cur = FakeCursor({"FROM survey_pending_courses": [course]})
    rr.approve_course(cur, "c1")
    assert index_of(cur, "DELETE FROM survey_ratings") < index_of(cur, "UPDATE survey_ratings")
    (sql, params), _ = cur.statements("UPDATE survey_ratings")
    assert "course_code = %s" in sql and "pending_course_id = NULL" in sql
    assert params == ("CS9999", "c1")


def test_moved_ratings_on_an_untaught_pair_are_held():
    # A merge is a judgment about the person, not about who taught the course, and the form
    # skipped the pair check while the entry was pending.
    cur = FakeCursor({"FROM survey_pending_professors": [PENDING],
                      "SELECT 1 FROM professors": [{"?column?": 1}],
                      "RETURNING id::text": [{"id": "r1"}, {"id": "r2"}]})
    summary = rr.merge_professor(cur, "p1", "jane-doe")
    _, (sql, params) = cur.statements("UPDATE survey_ratings")
    assert "status = 'held'" in sql and "concat_ws(',', r.hold_reasons, 'unverified_pair')" in sql
    assert "AND NOT (EXISTS (SELECT 1 FROM banner_course_instructors" in sql
    assert "course_code = r.course_code AND professor_slug = r.professor_slug" in sql
    assert params == (["r1", "r2"],)
    assert "moved 2 rating(s)" in summary


def test_merge_course_accepts_a_banner_only_code():
    course = {"id": "c1", "code": "CS1880", "name": "Discrete", "status": "pending"}
    cur = FakeCursor({"FOR UPDATE": [course], "banner_course_offerings": [{"x": 1}]})
    rr.merge_course(cur, "c1", "CS1800")
    assert cur.statements("UPDATE survey_ratings")[0][1] == ("CS1800", "c1")
    cur = FakeCursor({"FOR UPDATE": [course]})
    with pytest.raises(rr.ReviewError):
        rr.merge_course(cur, "c1", "ZZ0000")
    assert not cur.statements("DELETE") and not cur.statements("UPDATE")


def test_list_matches_last_names_on_the_folded_key_and_escapes_wildcards():
    def like_param(name_key):
        cur = FakeCursor({"FROM survey_pending_professors": [
            {"id": "p1", "name": "Ana Muñoz", "name_key": name_key, "department": None, "n": 1}]})
        rr.list_pending(cur)
        return next(p for s, p in cur.calls if "name_key LIKE" in s)[0]
    assert like_param("ana munoz") == "% munoz"
    assert like_param("ana mu%n_z") == r"% mu\%n\_z"


def test_approve_rating_only_touches_held_rows():
    cur = FakeCursor({"UPDATE survey_ratings": [{"id": "abcd1234"}]})
    rr.approve_rating(cur, "abcd1234")
    (sql, params), = cur.calls
    assert "status = 'held'" in sql and "'accepted'" in sql
    assert "updated_at" not in sql
    assert params == ("abcd1234%",)
    with pytest.raises(rr.ReviewError):
        rr.approve_rating(FakeCursor(), "abcd1234")


def test_list_prints_no_hashes(capsys):
    held = {"id": "abcd1234-0000", "professor": "jane-doe", "course": "CS2500",
            "term_label": "Fall 2025", "rating": 2, "difficulty": 5, "hold_reasons": "burst",
            "agent_decision": None, "agent_reason": None,
            "comment": "x" * 100, "created_at": "2026-10-01",
            "device_hash": "DEVICEHASH", "ip_hash": "IPHASH"}
    cur = FakeCursor({"comment_status = 'pending'": [], "FROM survey_ratings": [held]})
    rr.list_pending(cur)
    out = capsys.readouterr().out
    assert "abcd1234" in out and "jane-doe" in out and "x" * 80 in out and "x" * 81 not in out
    assert "difficulty 5/5" in out
    assert "DEVICEHASH" not in out and "IPHASH" not in out


def test_list_prints_each_waiting_comment_in_full(capsys):
    waiting = {"id": "beef5678-0000", "professor": "jane-doe", "course": "CS2500", "status": "accepted",
               "rating": 4, "comment": "y" * 300, "updated_at": "2026-10-01",
               "comment_check": "unchecked", "comment_check_reason": None}
    cur = FakeCursor({"comment_status = 'pending'": [waiting]})
    summary = rr.list_pending(cur)
    out = capsys.readouterr().out
    assert "Comments to review (1):" in out and "beef5678" in out and "y" * 300 in out
    assert "rating accepted" in out and "1 comments to review" in summary
    assert "not yet checked" in out
    assert "approve-comment beef5678@2026-10-01" in out


def test_list_shows_each_comments_check_and_puts_flagged_first(capsys):
    rows = [{"id": f"beef567{i}-0000", "professor": "jane-doe", "course": "CS2500", "status": "accepted",
             "rating": 4, "comment": "fine", "updated_at": "2026-10-01",
             "comment_check": check, "comment_check_reason": reason}
            for i, (check, reason) in enumerate((("review", "blocked"), ("allow", None),
                                                 ("unchecked", "duplicate")))]
    cur = FakeCursor({"comment_status = 'pending'": rows})
    rr.list_pending(cur)
    out = capsys.readouterr().out
    assert "flagged: blocked" in out and "  clean  " in out and "not yet checked (duplicate)" in out
    sql = next(s for s, _ in cur.calls if "comment_status = 'pending'" in s)
    assert "ORDER BY r.comment_check IS DISTINCT FROM 'review', r.updated_at" in sql


def test_approve_comment_only_touches_waiting_comments():
    cur = FakeCursor({"UPDATE survey_ratings": [{"id": "abcd1234"}]})
    rr.approve_comment(cur, "abcd1234@2026-10-01T00:00:00+00:00")
    (sql, params), = cur.calls
    assert "comment_status = 'approved'" in sql and "comment_status = 'pending'" in sql
    assert "AND updated_at = %s::timestamptz" in sql
    # Sets nothing else: updated_at stays put, so a later edit still waits for review.
    assert "status = 'held'" not in sql
    assert "SET comment_status = 'approved', comment_next_check_at = NULL WHERE" in sql
    # Off the moderation queue, so a run racing the approval can't hold the rating.
    assert "comment_next_check_at = NULL" in sql
    assert params == ("abcd1234%", "2026-10-01T00:00:00+00:00")
    with pytest.raises(rr.ReviewError):
        rr.approve_comment(FakeCursor(), "abcd1234@2026-10-01T00:00:00+00:00")


def test_approve_comment_needs_the_version_list_printed():
    for bad in ("abcd1234", "abcd1234@", "abcd1234@yesterday"):
        with pytest.raises(rr.ReviewError):
            rr.approve_comment(FakeCursor({"UPDATE survey_ratings": [{"id": "abcd1234"}]}), bad)


def test_reject_comment_drops_the_text_and_keeps_the_rating():
    cur = FakeCursor({"UPDATE survey_ratings": [{"id": "abcd1234"}]})
    rr.reject_comment(cur, "abcd1234")
    (sql, params), = cur.calls
    assert sql.startswith("UPDATE") and "comment = NULL" in sql and "comment_status = NULL" in sql
    # The rating stays out of hold_reasons: a non-NULL one exempts it from the surge counts.
    assert "hold_reasons" not in sql and "comment_hash" not in sql
    assert "comment_check = NULL" in sql and "comment_next_check_at = NULL" in sql
    # An approved one too: the model may have published it since list, or allowed it on a held rating.
    assert "WHERE id::text LIKE %s AND comment_status IN ('pending', 'approved')" in sql and params == ("abcd1234%",)
    with pytest.raises(rr.ReviewError):
        rr.reject_comment(FakeCursor(), "abcd1234")


def test_list_shows_the_agent_decision_and_reason(capsys):
    base = {"id": "abcd1234-0000", "professor": "jane-doe", "course": "CS2500",
            "term_label": None, "rating": 2, "difficulty": None, "hold_reasons": "burst",
            "comment": "hi", "created_at": "2026-10-01"}
    rejected = dict(base, agent_decision="reject", agent_reason="templated cluster[2J")
    unreviewed = dict(base, id="ffff5678-0000", agent_decision=None, agent_reason=None)
    rr.list_pending(FakeCursor({"comment_status = 'pending'": [], "FROM survey_ratings": [rejected, unreviewed]}))
    out = capsys.readouterr().out
    assert "agent: reject (templated cluster?[2J)" in out
    assert "agent: -" in out and "" not in out


def test_list_prints_a_held_ratings_already_approved_comment_whole(capsys):
    long = "Clear lectures and fair exams. " * 5
    row = {"id": "abcd1234-0000", "professor": "jane-doe", "course": "CS2500", "term_label": None,
           "rating": 4, "difficulty": None, "hold_reasons": "silent_hold", "agent_decision": None,
           "agent_reason": None, "comment": long, "comment_status": "approved", "created_at": "2026-10-01"}
    rr.list_pending(FakeCursor({"comment_status = 'pending'": [], "FROM survey_ratings": [row]}))
    out = capsys.readouterr().out
    assert f"comment already approved, shows with the rating: {long!r}\n      reject-comment abcd1234\n" in out


def test_list_shows_the_agent_decision_and_reason_on_pending_courses(capsys):
    base = {"id": "c1", "code": "ENVR1110", "name": "Typo", "n": 1, "in_catalog": False}
    escalated = dict(base, agent_decision="escalate", agent_reason="jane-doe: 2 candidates (A, B)[2J")
    unreviewed = dict(base, id="c2", code="BIO2299", agent_decision=None, agent_reason=None)
    rr.list_pending(FakeCursor({"FROM survey_pending_courses": [escalated, unreviewed]}))
    out = capsys.readouterr().out
    assert "agent: escalate (jane-doe: 2 candidates (A, B)?[2J)" in out
    assert "BIO2299  Typo  1 rating(s)  not in course_catalog  agent: -" in out


def test_reject_rating_only_deletes_held_rows():
    cur = FakeCursor({"DELETE FROM survey_ratings": [{"id": "abcd1234", "comment_hash": None}]})
    rr.reject_rating(cur, "abcd1234")
    assert "status = 'held'" in cur.calls[0][0]
    assert not cur.statements("INSERT INTO rating_flags")  # no comment, nothing to remember
    with pytest.raises(rr.ReviewError):
        rr.reject_rating(FakeCursor(), "abcd1234")


def test_list_strips_control_characters(capsys):
    evil = "[2J"
    held = {"id": "abcd1234-0000", "professor": "jane-doe", "course": "CS2500",
            "term_label": None, "rating": 2, "difficulty": None, "hold_reasons": "burst",
            "agent_decision": None, "agent_reason": None,
            "comment": "hi" + evil, "created_at": "2026-10-01"}
    waiting = {"id": "beef5678-0000", "professor": "jane-doe", "course": "CS2500", "status": "accepted",
               "rating": 2, "comment": "yo" + evil, "updated_at": "2026-10-01",
               "comment_check": "review", "comment_check_reason": "x" + evil}
    cur = FakeCursor({"comment_status = 'pending'": [waiting], "FROM survey_ratings": [held],
                      "FROM survey_pending_professors": [{"id": "p1", "name": "Eve" + evil,
                                                          "name_key": "eve x", "department": evil,
                                                          "n": 1}],
                      "FROM survey_pending_courses": [{"id": "c1", "code": evil, "name": evil,
                                                       "n": 1, "in_catalog": False,
                                                       "agent_decision": evil, "agent_reason": evil}]})
    rr.list_pending(cur)
    assert "" not in capsys.readouterr().out


SECRET = "s" * 32


class FakeConn:
    def __init__(self, cur):
        self.cur, self.commits = cur, 0

    def cursor(self, cursor_factory=None):
        cur = self.cur

        class Ctx:
            def __enter__(self):
                return cur

            def __exit__(self, *a):
                return False
        return Ctx()

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.mark.parametrize("argv", [["approve-rating", "beef5678"], ["reject-rating", "beef5678"],
                                  ["remove-comment", "abcdef123456"], ["approve-professor", "beef5678"],
                                  ["approve-comment", "beef5678"], ["reject-comment", "beef5678"]])
def test_commands_that_change_pages_bump_data_version(argv, monkeypatch):
    cur = FakeCursor()
    monkeypatch.setattr(rr, "run", lambda c, args: "ok")
    monkeypatch.setattr(rr, "connect", lambda: FakeConn(cur))
    assert rr.main(argv) == 0
    assert any("'data_version'" in sql for sql, _ in cur.calls)


@pytest.mark.parametrize("argv", [["list"], ["purge-ip"]])
def test_read_only_commands_do_not_bump_data_version(argv, monkeypatch):
    cur = FakeCursor()
    monkeypatch.setattr(rr, "run", lambda c, args: "ok")
    monkeypatch.setattr(rr, "connect", lambda: FakeConn(cur))
    assert rr.main(argv) == 0
    assert not any("'data_version'" in sql for sql, _ in cur.calls)


def test_remove_comment_finds_the_review_by_its_public_id(monkeypatch):
    import survey_reviews
    monkeypatch.setenv("RATING_SECRET", SECRET)
    target, other = "11111111-0000-0000-0000-000000000000", "22222222-0000-0000-0000-000000000000"
    cur = FakeCursor({"SELECT id FROM survey_ratings": [{"id": other}, {"id": target}],
                      "UPDATE survey_ratings": [{"id": target}]})
    rr.remove_comment(cur, survey_reviews.public_id(SECRET, target))
    (sql, params), = cur.statements("UPDATE")
    assert "comment = NULL" in sql and "comment_hash" not in sql and params == (target,)
    assert "comment_status = NULL" in sql
    assert "hold_reasons" not in sql   # a comment written again just waits in pending
    # Only a shown comment has a public id to report.
    assert "comment_status = 'approved'" in cur.calls[0][0]


def test_remove_comment_with_an_unknown_id_raises(monkeypatch):
    monkeypatch.setenv("RATING_SECRET", SECRET)
    cur = FakeCursor({"SELECT id FROM survey_ratings": [{"id": "11111111-0000-0000-0000-000000000000"}]})
    with pytest.raises(rr.ReviewError):
        rr.remove_comment(cur, "abcdef123456")


def test_remove_comment_needs_the_rating_secret(monkeypatch):
    monkeypatch.delenv("RATING_SECRET", raising=False)
    with pytest.raises(rr.ReviewError):
        rr.remove_comment(FakeCursor(), "abcdef123456")


def _abuse_cursor(network):
    return FakeCursor({"SELECT device_hash": [{"device_hash": "d", "ip_hash": "i", "network_type": network}],
                       "DELETE FROM survey_ratings": [{"id": "abcd1234", "comment_hash": None}]})


def test_abuse_reject_flags_device_and_ip_then_deletes():
    cur = _abuse_cursor("other")
    rr.reject_rating(cur, "abcd1234", abuse=True)
    device, ip = cur.statements("INSERT INTO rating_flags")
    assert "ON CONFLICT" in device[0] and "DO NOTHING" in device[0] and device[1] == ("device", "d")
    assert "DO UPDATE SET created_at = now()" in ip[0] and ip[1] == ("ip", "i")
    delete = index_of(cur, "DELETE FROM survey_ratings")
    assert cur.calls.index(device) < delete and cur.calls.index(ip) < delete


def test_abuse_reject_on_campus_flags_only_the_device():
    cur = _abuse_cursor("campus")
    rr.reject_rating(cur, "abcd1234", abuse=True)
    assert [p for _, p in cur.statements("INSERT INTO rating_flags")] == [("device", "d")]


def test_abuse_reject_on_mobile_flags_only_the_device():
    cur = _abuse_cursor("mobile")
    rr.reject_rating(cur, "abcd1234", abuse=True)
    assert [p for _, p in cur.statements("INSERT INTO rating_flags")] == [("device", "d")]


def test_abuse_reject_with_a_purged_ip_flags_only_the_device():
    cur = FakeCursor({"SELECT device_hash": [{"device_hash": "d", "ip_hash": None, "network_type": "other"}],
                      "DELETE FROM survey_ratings": [{"id": "abcd1234", "comment_hash": None}]})
    rr.reject_rating(cur, "abcd1234", abuse=True)
    assert [p for _, p in cur.statements("INSERT INTO rating_flags")] == [("device", "d")]


def test_abuse_reject_of_a_missing_id_flags_nothing():
    cur = FakeCursor()
    with pytest.raises(rr.ReviewError):
        rr.reject_rating(cur, "abcd1234", abuse=True)
    assert not cur.statements("INSERT INTO rating_flags") and not cur.statements("DELETE")


def test_reject_without_abuse_flags_nothing():
    cur = _abuse_cursor("other")
    rr.reject_rating(cur, "abcd1234")
    assert not cur.statements("INSERT INTO rating_flags")


def test_reject_rating_remembers_its_comment_so_a_resend_waits_for_review():
    cur = FakeCursor({"DELETE FROM survey_ratings": [{"id": "abcd1234", "comment_hash": "h1"}]})
    rr.reject_rating(cur, "abcd1234")
    (flag,) = cur.statements("INSERT INTO rating_flags")
    assert "VALUES ('comment', %s)" in flag[0] and "ON CONFLICT DO NOTHING" in flag[0] and flag[1] == ("h1",)
    assert "RETURNING id, comment_hash" in cur.calls[0][0]


def test_parse_reject_rating_abuse_flag():
    assert rr.parse_args(["reject-rating", "--abuse", "ab12cd34"]).abuse is True
    assert rr.parse_args(["reject-rating", "ab12cd34"]).abuse is False


def test_approve_alias_sets_approved_on_a_row_that_is_not_approved():
    cur = FakeCursor({"UPDATE professor_aliases": [{"alias_key": "bob", "slug": "robert-smith"}]})
    summary = rr.approve_alias(cur, "7")
    (sql, params), = cur.calls
    assert "SET status = %s" in sql and "status <> %s" in sql
    assert params == ("approved", 7, "approved")
    assert "bob" in summary and "robert-smith" in summary


def test_reject_alias_sets_rejected_on_a_row_that_is_not_rejected():
    cur = FakeCursor({"UPDATE professor_aliases": [{"alias_key": "bob", "slug": "robert-smith"}]})
    summary = rr.reject_alias(cur, "7")
    (sql, params), = cur.calls
    assert "SET status = %s" in sql and "status <> %s" in sql
    assert params == ("rejected", 7, "rejected")
    assert "bob" in summary


@pytest.mark.parametrize("command", [rr.approve_alias, rr.reject_alias])
def test_alias_commands_raise_for_a_missing_or_already_set_row(command):
    with pytest.raises(rr.ReviewError):
        command(FakeCursor(), "7")


@pytest.mark.parametrize("command", [rr.approve_alias, rr.reject_alias])
def test_alias_commands_raise_for_a_non_integer_id_without_querying(command):
    cur = FakeCursor()
    for bad in ("abc", "1; DROP", "", "1.5"):
        with pytest.raises(rr.ReviewError):
            command(cur, bad)
    assert not cur.calls


def test_list_prints_pending_aliases_cleaned(capsys):
    cur = FakeCursor({"FROM professor_aliases": [
        {"id": 3, "alias_key": "bob", "slug": "robert-smith", "source": "merge"}]})
    rr.list_pending(cur)
    out = capsys.readouterr().out
    assert "Pending aliases (1):" in out
    assert "  3  bob? -> robert-smith  merge" in out
    assert "" not in out


def test_parse_alias_commands():
    assert rr.parse_args(["approve-alias", "7"]).id == "7"
    assert rr.parse_args(["reject-alias", "7"]).command == "reject-alias"
