"""Team email through Resend: one sender; feedback goes to the team inbox, the review digest to its own.

Every sender (this one and usage_alert) runs RECORD_SEND after Resend accepts an email, so the
review digest can meter Resend usage without a full-access key."""

import os

import requests as http_requests

TEAM_EMAIL = "feedback@ratemyhusky.com"
DIGEST_EMAIL = "ratings@ratemyhusky.com"
RECORD_SEND = "INSERT INTO email_sends DEFAULT VALUES"


# send_team_email_status results. UNKNOWN is a request that may have reached Resend before it
# failed (a read timeout, say), so the email may still have gone out.
SENT = "sent"
NOT_SENT = "not_sent"
UNKNOWN = "unknown"


def send_team_email(subject, text, reply_to=None, to=None, html=None):
    """True when Resend accepted the email. Never raises; logs why it didn't send."""
    return send_team_email_status(subject, text, reply_to, to, html) == SENT


def send_team_email_status(subject, text, reply_to=None, to=None, html=None):
    """SENT when Resend accepted the email, NOT_SENT when we know nothing went out (no key,
    no connection, or Resend answered with an error), UNKNOWN when the request failed
    after it may have been delivered. A caller that gives back a quota for a failed send
    should do so only for NOT_SENT. Never raises; logs why it didn't send."""
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        print("[notify] RESEND_API_KEY not configured")
        return NOT_SENT
    payload = {"from": f"RateMyHusky <{TEAM_EMAIL}>", "to": [to or TEAM_EMAIL], "subject": subject, "text": text}
    if html:
        payload["html"] = html
    if reply_to:
        payload["reply_to"] = reply_to
    try:
        resp = http_requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=10,
        )
    except (http_requests.exceptions.ConnectionError, http_requests.exceptions.ConnectTimeout) as e:
        # Never got a connection, so nothing was sent. (A ReadTimeout is not a ConnectionError.)
        print(f"[notify] Resend request error: {type(e).__name__}")
        return NOT_SENT
    except Exception as e:
        print(f"[notify] Resend request error: {type(e).__name__}")
        return UNKNOWN
    if not resp.ok:
        print(f"[notify] Resend error {resp.status_code}")
        return NOT_SENT
    return SENT

