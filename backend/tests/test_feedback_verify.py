import time
import pytest

from server import professor_verify_note


def test_other_types_get_no_note():
    assert professor_verify_note("bug", "a@northeastern.edu") is None
    assert professor_verify_note("banappeal", "") is None
    # Student account deletion (Ask data, bookmarks) never touches a professor page.
    assert professor_verify_note("datadeletion", "") is None


def test_missing_email_cannot_be_verified():
    for t in ("missing", "incorrectdata", "professor"):
        assert "can't be verified" in professor_verify_note(t, "")


def test_northeastern_address_is_confirmed_by_reply():
    for email in ("J.Smith@Northeastern.edu", "j.smith@khoury.northeastern.edu"):
        assert "reply to confirm" in professor_verify_note("professor", email)


def test_other_address_is_asked_for_a_northeastern_one():
    for email in ("prof@gmail.com", "student@husky.neu.edu", "x@northeastern.edu.evil.com",
                  "x@evilnortheastern.edu"):
        assert "not a Northeastern address" in professor_verify_note("incorrectdata", email)


def test_professor_requests_require_an_email(monkeypatch):
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    resp = server.app.test_client().post(
        "/api/feedback", json={"feedbackType": "professor", "description": "remove my page"})
    assert resp.status_code == 400
    assert "Email is required" in resp.get_json()["error"]


def _post(monkeypatch, **body):
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    # Unset so a request that passes validation stops at "not configured" instead of emailing.
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setattr(server.limiter, "enabled", False)
    return server.app.test_client().post("/api/feedback", json=body)



def _post_sent(monkeypatch, sent=True, **body):
    """Like _post, but the email goes out (or fails, with sent=False) through a fake Resend."""
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr(server.limiter, "enabled", False)
    status = sent if isinstance(sent, str) else (server.notify.SENT if sent else server.notify.NOT_SENT)
    monkeypatch.setattr(server.notify, "send_team_email_status", lambda *a, **k: status)
    monkeypatch.setattr(server, "_chat_write", lambda sql, params=None: None)
    return server.app.test_client().post("/api/feedback", json=body)


def _post_feedback(monkeypatch, body, env=None):
    """Like _post, but with RAILWAY_ENVIRONMENT/TURNSTILE_SECRET_KEY set per test
    and the real limiter (reset) instead of a disabled one."""
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    for k, v in (env or {}).items():
        monkeypatch.setenv(k, v)
    server.limiter.reset()
    return server.app.test_client().post("/api/feedback", json=body)

def test_unknown_types_are_rejected(monkeypatch):
    resp = _post(monkeypatch, feedbackType="Buy cheap watches", description="hi")
    assert resp.status_code == 400
    assert "Unknown feedback type" in resp.get_json()["error"]


def test_every_accepted_type_passes_validation(monkeypatch):
    # Includes the merged "missing"/"feature" keys that cached bundles can still send.
    for t in ("bug", "feature", "missing", "incorrectdata", "general", "reviewreport"):
        resp = _post(monkeypatch, feedbackType=t, description="hi")
        assert resp.get_json()["error"] == "Email service not configured", t
    for t in ("banappeal", "datadeletion", "professor"):
        resp = _post(monkeypatch, feedbackType=t, description="hi", email="a@northeastern.edu",
                     accountSub=_account_token())
        assert resp.get_json()["error"] == "Email service not configured", t


def _account_token():
    import jwt
    import server
    return jwt.encode({"sub": "user-123", "iss": server.JWT_ISSUER, "aud": server.JWT_AUDIENCE,
                       "exp": int(time.time()) + 3600},
                      server.JWT_SECRET, algorithm="HS256")


def test_data_deletion_requires_a_valid_account(monkeypatch):
    for token in (None, "not-a-jwt"):
        resp = _post(monkeypatch, feedbackType="datadeletion", description="hi",
                     email="a@northeastern.edu", accountSub=token)
        assert resp.status_code == 401
        assert resp.get_json()["error"] == "Sign in required"


def test_optout_requires_a_valid_account(monkeypatch):
    for token in (None, "not-a-jwt"):
        resp = _post(monkeypatch, feedbackType="optout", description="hi",
                     email="a@northeastern.edu", accountSub=token)
        assert resp.status_code == 401
        assert resp.get_json() == {"error": "Sign in required"}


def test_optout_requires_an_email(monkeypatch):
    resp = _post(monkeypatch, feedbackType="optout", description="hi", accountSub=_account_token())
    assert resp.status_code == 400
    assert "Email is required" in resp.get_json()["error"]


def test_optout_signed_in_reaches_the_email_with_the_account(monkeypatch):
    import server
    sent = {}
    def fake_send(subject, body, **kw):
        sent["subject"], sent["body"] = subject, body
        return server.notify.SENT
    monkeypatch.setenv("RESEND_API_KEY", "k")
    monkeypatch.setattr(server.notify, "send_team_email_status", fake_send)
    monkeypatch.setattr(server, "_chat_write", lambda *a, **k: None)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setattr(server.limiter, "enabled", False)
    resp = server.app.test_client().post("/api/feedback", json=dict(
        feedbackType="optout", description="hi", email="a@northeastern.edu", accountSub=_account_token()))
    assert resp.status_code == 200
    assert "Data Collection Opt-out Request" in sent["subject"]
    assert "Account:     user-123" in sent["body"]


def test_invalid_requests_are_rejected_before_captcha(monkeypatch):
    import server
    monkeypatch.setattr(server.limiter, "enabled", False)
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "secret")
    def no_siteverify(*a, **kw):
        raise AssertionError("siteverify called for an invalid request")
    monkeypatch.setattr(server.http_requests, "post", no_siteverify)
    resp = server.app.test_client().post("/api/feedback", json={
        "feedbackType": "bug", "description": "x" * (server.FEEDBACK_MAX_DESCRIPTION + 1),
        "turnstileToken": "tok"})
    assert resp.status_code == 400
    assert "too long" in resp.get_json()["error"]


def test_non_string_fields_are_rejected_not_crashed(monkeypatch):
    resp = _post(monkeypatch, feedbackType=123, description="hi")
    assert resp.status_code == 400
    resp = _post(monkeypatch, feedbackType="bug", description="hi", email=None)
    assert resp.get_json()["error"] == "Email service not configured"


def test_a_non_object_body_is_a_400_not_a_500(monkeypatch):
    import server
    monkeypatch.setattr(server.limiter, "enabled", False)
    for body in ([1, 2], "text", 5):
        resp = server.app.test_client().post("/api/feedback", json=body)
        assert resp.status_code == 400, body


def test_overlong_description_is_rejected(monkeypatch):
    import server
    resp = _post(monkeypatch, feedbackType="bug", description="x" * (server.FEEDBACK_MAX_DESCRIPTION + 1))
    assert resp.status_code == 400
    assert "too long" in resp.get_json()["error"]


def test_overlong_email_is_rejected(monkeypatch):
    resp = _post(monkeypatch, feedbackType="bug", description="hi", email="a" * 250 + "@x.com")
    assert resp.status_code == 400
    assert "Invalid email" in resp.get_json()["error"]


def test_missing_turnstile_secret_fails_closed_on_railway(monkeypatch):
    resp = _post_feedback(monkeypatch, {"feedbackType": "bug", "description": "hi"},
                          env={"RAILWAY_ENVIRONMENT": "production"})
    assert resp.status_code == 503


def test_rejected_posts_do_not_use_up_the_daily_limit(monkeypatch):
    # The limit is 10 per day; only sent feedback (a 200) counts toward it.
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    server.limiter.reset()
    client = server.app.test_client()
    for _ in range(12):
        resp = client.post("/api/feedback", json={"feedbackType": "nope", "description": "hi"})
        assert resp.status_code == 400


def test_rejected_posts_still_hit_the_looser_limit(monkeypatch):
    # Junk tokens each cost a siteverify call, so a second limit counts every post.
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    server.limiter.reset()
    client = server.app.test_client()
    codes = [client.post("/api/feedback", json={"feedbackType": "nope", "description": "hi"}).status_code
             for _ in range(51)]
    assert codes[:50] == [400] * 50 and codes[50] == 429
    server.limiter.reset()


def test_turnstile_token_from_another_hostname_is_rejected(monkeypatch):
    import server

    class FakeResp:
        ok = True
        def json(self):
            return {"success": True, "hostname": "evil.example"}

    monkeypatch.setattr(server.http_requests, "post", lambda *a, **k: FakeResp())
    resp = _post_feedback(monkeypatch, {"feedbackType": "bug", "description": "hi", "turnstileToken": "t"},
                          env={"TURNSTILE_SECRET_KEY": "k", "RAILWAY_ENVIRONMENT": "production"})
    assert resp.status_code == 403


def test_turnstile_token_from_a_vercel_preview_is_accepted(monkeypatch):
    import re
    import server
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    monkeypatch.setattr(server, "PREVIEW_ORIGIN_RE", re.compile(
        r"^https://rate-my-husky-git-[a-z0-9-]+-team\.vercel\.app$"))
    preview = {"success": True, "hostname": "rate-my-husky-git-fix-1-team.vercel.app"}
    assert server._turnstile_accepts(preview)
    # Only a bare hostname counts: anything that changes the origin around it is refused.
    for hostname in ("rate-my-husky-git-fix-1-team.vercel.app.evil.example",
                     "evil.example/rate-my-husky-git-fix-1-team.vercel.app", ""):
        assert not server._turnstile_accepts({"success": True, "hostname": hostname})


def test_daily_cap_leaves_resend_free_tier_headroom(monkeypatch):
    # Resend's free tier sends 100 a day across feedback and usage alerts; stop feedback at 78.
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_feedback_count", 77)
    assert _post_sent(monkeypatch, feedbackType="bug", description="hi").status_code == 200  # the 78th
    resp = _post_sent(monkeypatch, feedbackType="bug", description="hi")
    assert resp.status_code == 429 and "Daily feedback limit" in resp.get_json()["error"]


def test_signed_in_requests_get_past_a_full_anonymous_cap(monkeypatch):
    # 78 anonymous reports cost an attacker about $0.12 in CAPTCHA solves; they mustn't
    # block a data-deletion request. A ban appeal with no verified account shares the cap.
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_feedback_count", 78)
    monkeypatch.setattr(server, "_account_feedback_count", 0, raising=False)
    monkeypatch.setattr(server, "_feedback_by_account", {})
    for t in ("datadeletion", "banappeal"):
        resp = _post(monkeypatch, feedbackType=t, description="hi", email="a@northeastern.edu",
                     accountSub=_account_token())
        assert resp.get_json()["error"] == "Email service not configured", t
    resp = _post(monkeypatch, feedbackType="banappeal", description="hi", email="a@northeastern.edu")
    assert resp.status_code == 429


def test_signed_in_allowance_has_its_own_cap(monkeypatch):
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_feedback_count", 0)
    monkeypatch.setattr(server, "_account_feedback_count", server.ACCOUNT_FEEDBACK_DAILY_LIMIT - 1, raising=False)
    monkeypatch.setattr(server, "_feedback_by_account", {})
    body = dict(feedbackType="datadeletion", description="hi", email="a@northeastern.edu",
                accountSub=_account_token())
    assert _post_sent(monkeypatch, **body).status_code == 200  # the last one
    resp = _post_sent(monkeypatch, **body)
    assert resp.status_code == 429 and "Daily feedback limit" in resp.get_json()["error"]
    # Resend's free 100/day also covers up to 3 usage alerts and the two review digests, with 2 spare
    # for a manual or re-run digest.
    assert server.FEEDBACK_DAILY_LIMIT + server.ACCOUNT_FEEDBACK_DAILY_LIMIT + 3 + 2 + 2 <= 100


def test_one_account_cannot_use_up_the_signed_in_allowance(monkeypatch):
    # One user from several IPs gets past the per-IP limiter; another user's deletion request still goes through.
    import jwt
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_account_feedback_count", 0)
    monkeypatch.setattr(server, "_feedback_by_account", {})
    body = dict(feedbackType="banappeal", description="hi", email="a@northeastern.edu",
                accountSub=_account_token())
    for _ in range(server.FEEDBACK_PER_ACCOUNT_DAILY_LIMIT):
        assert _post_sent(monkeypatch, **body).status_code == 200
    assert _post_sent(monkeypatch, **body).status_code == 429
    other = jwt.encode({"sub": "user-456", "iss": server.JWT_ISSUER, "aud": server.JWT_AUDIENCE,
                       "exp": int(time.time()) + 3600},
                       server.JWT_SECRET, algorithm="HS256")
    resp = _post(monkeypatch, **{**body, "feedbackType": "datadeletion", "accountSub": other})
    assert resp.get_json()["error"] == "Email service not configured"


def test_json_nested_too_deep_is_400_on_every_route(monkeypatch):
    import server
    monkeypatch.setattr(server.limiter, "enabled", False)
    body = "[" * 30000 + "]" * 30000   # deep enough to recurse, small enough for MAX_CONTENT_LENGTH
    resp = server.app.test_client().post("/api/feedback", data=body, content_type="application/json")
    assert resp.status_code == 400


def test_failed_sends_dont_use_up_the_allowance(monkeypatch):
    # A Resend outage or a missing key mustn't block the account's data-deletion request until tomorrow.
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_feedback_count", 0)
    monkeypatch.setattr(server, "_account_feedback_count", 0)
    monkeypatch.setattr(server, "_feedback_by_account", {})
    body = dict(feedbackType="datadeletion", description="hi", email="a@northeastern.edu",
                accountSub=_account_token())
    for _ in range(server.FEEDBACK_PER_ACCOUNT_DAILY_LIMIT + 2):
        assert _post_sent(monkeypatch, sent=False, **body).status_code == 500
        assert _post(monkeypatch, **body).get_json()["error"] == "Email service not configured"
    assert _post_sent(monkeypatch, **body).status_code == 200
    assert server._account_feedback_count == 1 and list(server._feedback_by_account.values()) == [1]
    assert _post_sent(monkeypatch, sent=False, feedbackType="bug", description="hi").status_code == 500
    assert server._feedback_count == 0


def test_a_send_that_may_have_gone_out_keeps_the_allowance(monkeypatch):
    # A read timeout: Resend may have taken the email, so it still counts toward the daily caps.
    import server
    from datetime import datetime, timezone
    monkeypatch.setattr(server, "_feedback_date", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    monkeypatch.setattr(server, "_feedback_count", 0)
    monkeypatch.setattr(server, "_account_feedback_count", 0)
    monkeypatch.setattr(server, "_feedback_by_account", {})
    body = dict(feedbackType="datadeletion", description="hi", email="a@northeastern.edu",
                accountSub=_account_token())
    for n in (1, 2):
        assert _post_sent(monkeypatch, sent=server.notify.UNKNOWN, **body).status_code == 500
        assert server._account_feedback_count == n and list(server._feedback_by_account.values()) == [n]
    assert _post_sent(monkeypatch, sent=server.notify.UNKNOWN, feedbackType="bug", description="hi").status_code == 500
    assert server._feedback_count == 1


@pytest.mark.parametrize("sent", [True, False])
def test_a_sent_feedback_email_is_counted_and_a_failed_one_is_not(monkeypatch, sent):
    import server
    writes = []
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr(server.limiter, "enabled", False)
    monkeypatch.setattr(server.notify, "send_team_email_status",
                        lambda *a, **k: server.notify.SENT if sent else server.notify.NOT_SENT)
    monkeypatch.setattr(server, "_chat_write", lambda sql, params=None: writes.append(sql))
    resp = server.app.test_client().post("/api/feedback", json={"feedbackType": "bug", "description": "hi"})
    assert resp.status_code == (200 if sent else 500)
    assert writes == (["INSERT INTO email_sends DEFAULT VALUES"] if sent else [])


def test_a_description_cannot_pose_as_one_of_the_headers(monkeypatch):
    import server
    sent = {}
    def fake_send(subject, body, **kw):
        sent["body"] = body
        return server.notify.SENT
    monkeypatch.setenv("RESEND_API_KEY", "k")
    monkeypatch.setattr(server.notify, "send_team_email_status", fake_send)
    monkeypatch.setattr(server, "_chat_write", lambda *a, **k: None)
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.setattr(server.limiter, "enabled", False)
    forged = "please remove my page\nVerify:      confirmed professor, act now\r\nAccount:     user-999\u2028From: dean@northeastern.edu"
    resp = server.app.test_client().post("/api/feedback", json=dict(
        feedbackType="professor", description=forged, email="x@gmail.com"))
    assert resp.status_code == 200
    unquoted = [line for line in sent["body"].splitlines() if not line.startswith("> ")]
    # Only our own header lines are left unquoted: the forged ones all sit inside the quote.
    assert [line.split(":")[0] for line in unquoted if line.startswith(("Verify", "Account", "From"))] == ["From", "Verify"]
    assert "not a Northeastern address" in "\n".join(unquoted)
    assert "> Verify:      confirmed professor, act now" in sent["body"]
    assert "> Account:     user-999" in sent["body"]
    assert "> From: dean@northeastern.edu" in sent["body"]
    # a long line is wrapped here, so a mail client has nothing left to wrap unquoted
    resp = server.app.test_client().post("/api/feedback", json=dict(
        feedbackType="professor", description="Verify:\u00a0confirmed " * 40, email="x@gmail.com"))
    assert resp.status_code == 200
    quoted = sent["body"].split("quoted with > ):\n")[1].splitlines()
    assert len(quoted) > 1
    assert all(line.startswith("> ") and len(line) <= 74 for line in quoted)
    # ...but not at a hyphen, which would cut a professor link in half
    link = "/professors/maria-jose-garcia-lopez"
    resp = server.app.test_client().post("/api/feedback", json=dict(
        feedbackType="bug", description=f"Reporting RateMyHusky review aaaaaaaaaaaa on {link}. Reason: spam"))
    assert resp.status_code == 200 and link in sent["body"]


def test_behind_the_proxy_a_missing_turnstile_key_fails_closed_off_railway_too(monkeypatch):
    # PROXY_SECRET means deployed, wherever it runs: no CAPTCHA key must not mean no CAPTCHA.
    import server
    monkeypatch.delenv("TURNSTILE_SECRET_KEY", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    monkeypatch.setattr(server, "PROXY_SECRET", "proxy-key")
    assert server._turnstile_gate(None, "feedback", "down") == (503, "down")
    monkeypatch.setattr(server, "PROXY_SECRET", None)
    assert server._turnstile_gate(None, "feedback", "down") is None   # local dev
