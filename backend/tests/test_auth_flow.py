import datetime
import time
import types
from urllib.parse import parse_qs, urlparse

import jwt
import server


def _client():
    return server.app.test_client()


def _start(client, query=""):
    """Start a sign-in; returns its state (as sent to Google)."""
    resp = client.get("/api/auth/google" + query)
    assert resp.status_code == 302
    state = parse_qs(urlparse(resp.headers["Location"]).query)["state"][0]
    cookies = [c for c in resp.headers.getlist("Set-Cookie") if c.startswith(server.AUTH_FLOW_COOKIE + state + "=")]
    assert cookies, "each sign-in stores a cookie named after its state"
    return state


def _fake_google(monkeypatch):
    class Resp:
        def __init__(self, body):
            self.status_code, self._body = 200, body

        def json(self):
            return self._body

    monkeypatch.setattr(server.http_requests, "post", lambda *a, **k: Resp({"access_token": "at"}))
    monkeypatch.setattr(server.http_requests, "get", lambda *a, **k: Resp(
        {"id": "u1", "email": "t@husky.neu.edu", "name": "T", "hd": "husky.neu.edu",
         "verified_email": True}))


def test_callback_without_matching_state_is_refused(monkeypatch):
    monkeypatch.setattr(server.http_requests, "post",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not exchange the code")))
    client = _client()
    resp = client.get("/api/auth/google/callback?code=attacker-code&state=x")
    assert "auth_error=state_mismatch" in resp.headers["Location"]
    _start(client)
    resp = client.get("/api/auth/google/callback?code=attacker-code&state=" + "a" * 43)
    assert "auth_error=state_mismatch" in resp.headers["Location"]


def test_two_tabs_signing_in_at_once_both_succeed(monkeypatch):
    _fake_google(monkeypatch)
    client = _client()
    first = _start(client, "?returnTo=/compare")
    second = _start(client, "?popup=1")
    resp = client.get(f"/api/auth/google/callback?code=c&state={first}")
    assert resp.status_code == 302 and "/compare#auth_token=" in resp.headers["Location"]
    resp = client.get(f"/api/auth/google/callback?code=c&state={second}")
    assert resp.status_code == 200 and b"auth_complete" in resp.data
    # each state works once: its cookie is deleted when used
    resp = client.get(f"/api/auth/google/callback?code=c&state={first}")
    assert "auth_error=state_mismatch" in resp.headers["Location"]


def _flow_cookies(client):
    return {c.key for c in client._cookies.values() if c.key.startswith(server.AUTH_FLOW_COOKIE)}


def test_abandoned_sign_ins_do_not_pile_up_cookies(monkeypatch):
    # Backing out of Google never reaches the callback, so each retry would add a cookie.
    server.limiter.reset()
    client = _client()
    states = []
    for i in range(6):
        # One flow per second, so their start times order them.
        monkeypatch.setattr(server, "time", types.SimpleNamespace(
            time=lambda i=i: 1_000_000 + i, perf_counter=time.perf_counter))
        states.append(_start(client))
    server.limiter.reset()
    assert _flow_cookies(client) == {server.AUTH_FLOW_COOKIE + s for s in states[-server.AUTH_FLOW_MAX:]}


def test_failed_callbacks_clear_their_flow_cookie(monkeypatch):
    server.limiter.reset()
    client = _client()
    state = _start(client)
    resp = client.get(f"/api/auth/google/callback?state={state}")   # no code: denied at Google
    assert "auth_error=no_code" in resp.headers["Location"]
    assert _flow_cookies(client) == set()
    # A malformed state from the query string never names a cookie to delete.
    resp = client.get("/api/auth/google/callback?code=c&state=bad;%20Path=/")
    assert "auth_error=state_mismatch" in resp.headers["Location"]
    assert not resp.headers.getlist("Set-Cookie")


def test_return_to_cannot_point_off_site(monkeypatch):
    _fake_google(monkeypatch)
    client = _client()
    state = _start(client, "?returnTo=//evil.example/")
    resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
    assert resp.headers["Location"].startswith(server.FRONTEND_URL + "/#auth_token=")


def test_return_to_only_keeps_paths_on_this_site():
    keep = ["/", "/compare?a=1&b=2", "/professor/jane-doe", "/catalog?q=a%20b"]
    for value in keep:
        assert server._safe_return_to(value) == value
    for value in ["//evil.com", "///evil.com", r"/\evil.com", r"\evil.com", "https://evil.com",
                  "javascript:alert(1)", "evil.com", "", None, 5]:
        assert server._safe_return_to(value) == "/", value
    # a long URL keeps its page, losing only the query, so the cookie stays under 4KB
    assert server._safe_return_to("/catalog?q=" + "x" * 5000) == "/catalog"
    assert server._safe_return_to("/" + "x" * 5000) == "/"


def test_a_return_path_that_escapes_long_still_fits_the_cookie():
    # é is one character but six in the cookie's JSON, so the cap counts what the cookie holds.
    assert server._safe_return_to("/" + "é" * 1499) == "/"
    assert server._safe_return_to("/catalog?q=" + "é" * 1499) == "/catalog"
    for ch in ("é", '"', "\x01"):
        longest = "/" + ch * 3000
        while server._safe_return_to(longest) == "/":
            longest = longest[:-1]
        resp = _client().get("/api/auth/google", query_string={"returnTo": longest})
        cookie, = [c for c in resp.headers.getlist("Set-Cookie") if c.startswith(server.AUTH_FLOW_COOKIE)]
        assert len(cookie.split(";", 1)[0].encode()) < 4096, repr(ch)


def _token(**claims):
    base = {"sub": "u1", "email": "t@husky.neu.edu", "name": "T",
            "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)}
    base.update(claims)
    return jwt.encode(base, "test-secret", algorithm="HS256")


def test_session_token_needs_our_issuer_and_audience():
    assert server.decode_session_token(_token(iss=server.JWT_ISSUER, aud=server.JWT_AUDIENCE))
    assert server.decode_session_token(_token()) is None
    assert server.decode_session_token(_token(iss=server.JWT_ISSUER, aud="something-else")) is None
    assert server.decode_session_token(None) is None
    assert server.decode_session_token("not.a.jwt") is None


def test_a_shared_network_gets_a_much_higher_sign_in_limit(monkeypatch):
    # All of campus shares an IP, so the 10/min per-IP limit applies only off shared networks.
    client = _client()
    monkeypatch.setattr(server, "_network_type", lambda: "campus")
    server.limiter.reset()
    for _ in range(25):
        assert client.get("/api/auth/google").status_code == 302
        assert client.get("/api/auth/me").status_code == 401
    monkeypatch.setattr(server, "_network_type", lambda: "other")
    server.limiter.reset()
    codes = [client.get("/api/auth/google").status_code for _ in range(11)]
    assert codes[:10] == [302] * 10 and codes[10] == 429
    server.limiter.reset()


def test_token_responses_are_not_cached_and_popup_values_are_js_strings(monkeypatch):
    server.limiter.reset()
    _fake_google(monkeypatch)
    client = _client()
    for query in ("?popup=1", "?returnTo=/compare"):
        state = _start(client, query)
        resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
        assert resp.headers["Cache-Control"] == "no-store"
    state = _start(client, "?popup=1")
    resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
    assert b'token: "ey' in resp.data
    assert ('}, "' + server.FRONTEND_URL + '");').encode() in resp.data
    server.limiter.reset()


def test_auth_comes_from_the_header_only_never_a_cookie():
    # A cookie would ride along on a cross-site form post: CSRF on every signed-in route.
    token = jwt.encode({"sub": "u1", "email": "t@husky.neu.edu", "name": "T",
                        "iss": server.JWT_ISSUER, "aud": server.JWT_AUDIENCE,
                        "exp": datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)},
                       server.JWT_SECRET, algorithm="HS256")
    server.limiter.reset()
    client = _client()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    client.set_cookie("auth_token", token)
    assert client.get("/api/auth/me").status_code == 401
    server.limiter.reset()


def test_a_token_without_an_expiry_is_refused():
    claims = {"sub": "u1", "email": "t@husky.neu.edu", "name": "T",
              "iss": server.JWT_ISSUER, "aud": server.JWT_AUDIENCE}
    assert server.decode_session_token(jwt.encode(claims, server.JWT_SECRET, algorithm="HS256")) is None


def _sign_in_with(monkeypatch, **profile):
    """The callback's redirect after Google answers with this profile (default: a good one)."""
    server.limiter.reset()
    _fake_google(monkeypatch)
    good = {"id": "u1", "email": "t@husky.neu.edu", "name": "T", "hd": "husky.neu.edu", "verified_email": True}
    monkeypatch.setattr(server.http_requests, "get", lambda *a, **k: type(
        "R", (), {"status_code": 200, "json": lambda self: {**good, **profile}})())
    client = _client()
    state = _start(client, "?returnTo=/compare")
    resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
    server.limiter.reset()
    return resp.headers["Location"]


def test_a_verified_husky_account_signs_in(monkeypatch):
    assert "#auth_token=" in _sign_in_with(monkeypatch)


def test_an_unverified_or_off_domain_email_is_refused(monkeypatch):
    for profile in ({"verified_email": False}, {"verified_email": None}, {"verified_email": "true"},
                    {"email": "t@gmail.com"}, {"email": "t@husky.neu.edu.evil.com"},
                    {"email": "t@nothusky.neu.edu"}, {"email": None}, {"hd": "gmail.com"}, {"hd": None}):
        location = _sign_in_with(monkeypatch, **profile)
        assert location.endswith("?auth_error=invalid_domain"), profile
    assert "#auth_token=" in _sign_in_with(monkeypatch, email="T@HUSKY.NEU.EDU")


def _boot(**env):
    """Run `import server` in a fresh interpreter with this environment; (exit code, stderr)."""
    import os, subprocess, sys
    clean = {k: v for k, v in os.environ.items() if k not in ("RAILWAY_ENVIRONMENT", "PROXY_SECRET")}
    clean.update({"ORACLE_DATABASE_URL": "postgresql://test:test@localhost:1/test", **env})
    run = subprocess.run([sys.executable, "-c", "import server"], cwd=os.path.dirname(server.__file__),
                         env=clean, capture_output=True, text=True, timeout=120)
    return run.returncode, run.stderr


def test_a_deployed_server_refuses_a_short_jwt_secret():
    code, err = _boot(JWT_SECRET="short", PROXY_SECRET="p" * 40)
    assert code != 0 and "JWT_SECRET must be at least 32 characters" in err
    code, err = _boot(JWT_SECRET="short", RAILWAY_ENVIRONMENT="production", PROXY_SECRET="p" * 40)
    assert code != 0 and "JWT_SECRET must be at least 32 characters" in err


def test_a_deployed_server_boots_with_a_long_jwt_secret_and_dev_keeps_short_ones():
    assert _boot(JWT_SECRET="x" * 32, PROXY_SECRET="p" * 40)[0] == 0
    assert _boot(JWT_SECRET="short")[0] == 0


def test_only_a_few_callbacks_wait_on_google_at_once(monkeypatch):
    server.limiter.reset()
    _fake_google(monkeypatch)
    client = _client()
    state = _start(client)
    for _ in range(server.GOOGLE_EXCHANGE_SLOTS):
        assert server._google_exchanges.acquire(blocking=False)
    try:
        resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
        # a page that retries, not a failed sign-in: the code is unused and the cookie is kept
        assert resp.status_code == 503 and b"location.reload()" in resp.data
        assert resp.headers["Cache-Control"] == "no-store"
        assert not resp.headers.getlist("Set-Cookie")
    finally:
        for _ in range(server.GOOGLE_EXCHANGE_SLOTS):
            server._google_exchanges.release()
    resp = client.get(f"/api/auth/google/callback?code=c&state={state}")
    assert "#auth_token=" in resp.headers["Location"]
    # every way out of the exchange gives its slot back
    def down(*a, **k):
        raise OSError("google down")
    monkeypatch.setattr(server.http_requests, "post", down)
    for _ in range(server.GOOGLE_EXCHANGE_SLOTS + 1):
        resp = client.get(f"/api/auth/google/callback?code=c&state={_start(client)}")
        assert "auth_error=timeout" in resp.headers["Location"]
    server.limiter.reset()
