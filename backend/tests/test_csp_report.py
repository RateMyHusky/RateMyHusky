import json
import os

import server


def _report(client, body, query="", **kw):
    return client.post("/api/csp-report" + query, data=json.dumps(body),
                       content_type="application/csp-report", **kw)


def test_reports_are_logged_without_query_strings(capsys):
    server.limiter.reset()
    client = server.app.test_client()
    resp = _report(client, {"csp-report": {
        "document-uri": "https://ratemyhusky.com/search?q=secret#x",
        "violated-directive": "script-src",
        "blocked-uri": "https://evil.example/x.js?t=1",
        "disposition": "enforce",
    }}, headers={"Origin": "null"})
    assert resp.status_code == 204
    line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("[csp] ")][-1]
    logged = json.loads(line[len("[csp] "):])
    assert logged["document-uri"] == "https://ratemyhusky.com/search"
    assert logged["blocked-uri"] == "https://evil.example/x.js"
    assert logged["violated-directive"] == "script-src"
    assert logged["disposition"] == "enforce"


def test_a_report_without_a_disposition_takes_it_from_the_report_uri(capsys):
    # WebKit sends no disposition; each policy's report-uri names its own.
    client = server.app.test_client()

    def logged(query, **report):
        server.limiter.reset()
        assert _report(client, {"csp-report": {"violated-directive": "base-uri", **report}}, query).status_code == 204
        line = [l for l in capsys.readouterr().out.splitlines() if l.startswith("[csp] ")][-1]
        return json.loads(line[len("[csp] "):])["disposition"]

    assert logged("?p=enforce") == "enforce"
    assert logged("?p=report") == "report"
    assert logged("?p=enforce", disposition="report") == "report"   # the browser's own answer wins
    assert logged("?p=made-up") == logged("") == ""


def test_each_csp_policy_reports_under_its_own_name():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "vercel.json")
    with open(path, encoding="utf-8") as f:
        headers = {h["key"]: h["value"] for rule in json.load(f)["headers"] for h in rule["headers"]}
    assert headers["Content-Security-Policy"].endswith("report-uri /api/csp-report?p=enforce")
    assert headers["Content-Security-Policy-Report-Only"].endswith("report-uri /api/csp-report?p=report")


def test_junk_bodies_are_a_204_and_log_nothing(capsys):
    server.limiter.reset()
    client = server.app.test_client()
    for body in ([1], "x", {"csp-report": "x"}, {}):
        assert _report(client, body).status_code == 204
    assert "[csp] " not in capsys.readouterr().out
