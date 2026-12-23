"""Response headers every API answer carries, whatever its status."""

import os

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")

import server


def _client():
    server.limiter.reset()
    return server.app.test_client()


def test_every_answer_carries_the_security_headers_including_hsts():
    client = _client()
    # A 401 from a route, a 404 from no route and a 405 from the wrong method all pass through
    # the same after_request hook.
    for resp in (client.get("/api/auth/me"), client.get("/api/no-such-route"), client.put("/api/auth/me")):
        assert resp.headers["X-Content-Type-Options"] == "nosniff", resp.status_code
        assert resp.headers["X-Frame-Options"] == "DENY", resp.status_code
        assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin", resp.status_code
        hsts = resp.headers["Strict-Transport-Security"]
        assert "max-age=31536000" in hsts and "includeSubDomains" in hsts, resp.status_code
    server.limiter.reset()
