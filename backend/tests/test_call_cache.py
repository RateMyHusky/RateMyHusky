import os
from types import SimpleNamespace

import pytest

from rag.eval.call_cache import CallCache, install, request_key, reserve_client_factory
from rag.key_pool import KeyPool
from rag.llm_adapter import LLMUnavailable


def _resp(content="hi", finish_reason="stop"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)],
        usage=SimpleNamespace(total_tokens=7),
    )


class FakeAdapter:
    def __init__(self, exc=None, reply=None):
        self.calls = 0
        self.exc = exc
        self.reply = reply

    def _create(self, model, est_tokens, **request):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.reply or _resp("answer-%d" % self.calls)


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


def test_billed_error_is_counted_not_cached(tmp_path):
    exc = Exception("bad request")
    exc.status_code = 400
    cache, ad = CallCache(str(tmp_path)), FakeAdapter(exc=exc)
    install(ad, cache)
    with pytest.raises(Exception):
        ad._create("m", 10, **_msgs("x"))
    assert cache.stopped is None
    assert cache.stats["paid"] == {"m": 1}
    assert os.listdir(os.path.join(str(tmp_path), "responses")) == []


@pytest.mark.parametrize("reply,request_extra", [
    (_resp(""), {}),
    (_resp("   "), {}),
    (_resp("not json"), {"response_format": {"type": "json_object"}}),
])
def test_unusable_reply_is_counted_not_cached(tmp_path, reply, request_extra):
    cache, ad = CallCache(str(tmp_path)), FakeAdapter(reply=reply)
    install(ad, cache)
    ad._create("m", 10, **_msgs("x"), **request_extra)
    ad._create("m", 10, **_msgs("x"), **request_extra)
    assert ad.calls == 2
    assert cache.stats == {"hits": {}, "paid": {"m": 2}}


def test_cut_off_reply_is_cached(tmp_path):
    cache, ad = CallCache(str(tmp_path)), FakeAdapter(reply=_resp("A fair grader [1", "length"))
    install(ad, cache)
    ad._create("m", 10, **_msgs("x"))
    again = ad._create("m", 10, **_msgs("x"))
    assert ad.calls == 1
    assert again.choices[0].finish_reason == "length"


class RawClient:
    """An OpenAI client stand-in: with_raw_response.create returns headers and parse()."""
    def __init__(self, left):
        self.left = left
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(
            with_raw_response=SimpleNamespace(create=self._create)))

    def _create(self, model, **request):
        self.calls += 1
        self.left -= 1
        headers = {"x-ratelimit-remaining-requests": str(self.left)}
        return SimpleNamespace(headers=headers, parse=lambda: _resp("ok"))


def test_reserve_benches_a_key_then_stops(tmp_path):
    from rag.llm_adapter import GroqAdapter
    clients = {"k1": RawClient(left=3), "k2": RawClient(left=2)}
    pool = KeyPool(entries=[{"key": k, "rpd_limit": 100, "tpd_limit": 10**9} for k in clients])
    cache = CallCache(str(tmp_path))
    adapter = GroqAdapter(pool, client_factory=reserve_client_factory(
        cache, pool, reserve=1, make_client=lambda key: clients[key]))
    install(adapter, cache)
    for text in ("a", "b", "c"):
        adapter._create("m", 10, **_msgs(text))
    # k1: 3 -> 2 -> 1 (benched at the reserve), k2: 2 -> 1 (benched)
    assert (clients["k1"].calls, clients["k2"].calls) == (2, 1)
    with pytest.raises(LLMUnavailable):
        adapter._create("m", 10, **_msgs("d"))
    assert cache.stopped == "Groq keys at the production reserve for m"
    assert adapter._create("m", 10, **_msgs("a")).choices[0].message.content == "ok"  # cached


def test_reserve_ignores_a_missing_header(tmp_path):
    client = RawClient(left=0)
    client.chat.completions.with_raw_response.create = lambda model, **r: SimpleNamespace(
        headers={}, parse=lambda: _resp("ok"))
    pool = KeyPool(entries=[{"key": "k1", "rpd_limit": 100, "tpd_limit": 10**9}])
    cache = CallCache(str(tmp_path))
    factory = reserve_client_factory(cache, pool, reserve=5, make_client=lambda key: client)
    factory("k1").chat.completions.create(model="m", messages=[])
    assert cache.at_reserve == set() and pool.acquire(10, model="m") is not None
