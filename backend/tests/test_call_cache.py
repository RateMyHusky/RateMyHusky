import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from rag.eval.call_cache import CallCache, install, request_key
from rag.llm_adapter import LLMUnavailable


def _resp(content="hi"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=SimpleNamespace(total_tokens=7),
    )


class FakeAdapter:
    def __init__(self, exc=None):
        self.calls = 0
        self.exc = exc

    def _create(self, model, est_tokens, **request):
        self.calls += 1
        if self.exc:
            raise self.exc
        return _resp("answer-%d" % self.calls)


def _msgs(text):
    return {"messages": [{"role": "user", "content": text}]}


def test_key_ignores_dict_order():
    assert request_key("m", {"a": 1, "b": 2}) == request_key("m", {"b": 2, "a": 1})


def test_key_changes_with_messages_and_model():
    base = request_key("m", _msgs("x"))
    assert request_key("m", _msgs("y")) != base
    assert request_key("n", _msgs("x")) != base


def test_second_call_is_a_hit(tmp_path):
    cache, ad = CallCache(str(tmp_path)), FakeAdapter()
    install(ad, cache)
    first = ad._create("m", 10, **_msgs("x"))
    second = ad._create("m", 10, **_msgs("x"))
    assert ad.calls == 1
    assert second.choices[0].message.content == first.choices[0].message.content
    assert second.choices[0].finish_reason == "stop"
    assert second.usage.total_tokens == 7
    assert cache.stats == {"hits": {"m": 1}, "paid": {"m": 1}}


def test_no_cache_flag_always_calls(tmp_path):
    cache, ad = CallCache(str(tmp_path)), FakeAdapter()
    install(ad, cache, use_cache=False)
    ad._create("m", 10, **_msgs("x"))
    ad._create("m", 10, **_msgs("x"))
    assert ad.calls == 2


def test_cap_stops_before_calling(tmp_path):
    cache, ad = CallCache(str(tmp_path), daily_cap=1), FakeAdapter()
    install(ad, cache)
    ad._create("m", 10, **_msgs("x"))
    with pytest.raises(LLMUnavailable):
        ad._create("m", 10, **_msgs("y"))
    assert ad.calls == 1
    assert cache.stopped == "daily cap reached for m"


def test_cap_counts_today_only(tmp_path):
    now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    cache = CallCache(str(tmp_path), now_fn=lambda: now)
    yesterday = (now - timedelta(days=1)).isoformat()
    with open(os.path.join(str(tmp_path), "calls.jsonl"), "w") as f:
        f.write(json.dumps({"ts": yesterday, "model": "m", "key": "k"}) + "\n")
    assert cache.paid_today("m") == 0
    cache.put("k2", "m", _resp())
    assert cache.paid_today("m") == 1


def test_rate_limit_sets_stopped_and_caches_nothing(tmp_path):
    exc = Exception("too many")
    exc.status_code = 429
    cache, ad = CallCache(str(tmp_path)), FakeAdapter(exc=exc)
    install(ad, cache)
    with pytest.raises(Exception) as info:
        ad._create("m", 10, **_msgs("x"))
    assert info.value is exc
    assert cache.stopped == "Groq keys out for m"
    assert os.listdir(os.path.join(str(tmp_path), "responses")) == []


def test_torn_calls_line_is_skipped(tmp_path):
    cache = CallCache(str(tmp_path))
    cache.log_paid("k", "m")
    with open(os.path.join(str(tmp_path), "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write('{"ts": "2026-')
    assert cache.paid_today("m") == 1


def test_billed_error_is_logged_not_cached(tmp_path):
    exc = Exception("bad request")
    exc.status_code = 400
    cache, ad = CallCache(str(tmp_path)), FakeAdapter(exc=exc)
    install(ad, cache)
    with pytest.raises(Exception):
        ad._create("m", 10, **_msgs("x"))
    assert cache.stopped is None
    assert cache.paid_today("m") == 1
    assert os.listdir(os.path.join(str(tmp_path), "responses")) == []
