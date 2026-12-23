"""Disk cache for the eval's Groq calls, and a reserve of daily requests left for production.

install() wraps GroqAdapter._create so a rerun never pays for the same request twice.
reserve_client_factory() reads Groq's own count of requests left today on every paid call,
so the eval stops while production still has `reserve` requests a key, whatever else spent
the keys (live Ask, other runs, testing)."""
import hashlib
import json
import os
from types import SimpleNamespace

from rag.eval.eval_common import save_json_atomic
from rag.llm_adapter import LLMUnavailable, _default_client_factory, _is_rate_limit

# Groq: x-ratelimit-remaining-requests "always refers to Requests Per Day (RPD)".
REMAINING_HEADER = "x-ratelimit-remaining-requests"
BENCH_SECONDS = 24 * 3600  # a key at the reserve stays unused for the rest of the run


def request_key(model, request):
    blob = json.dumps({"model": model, "request": request}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class CallCache:
    def __init__(self, root):
        self.root = root
        self.stopped = None
        self.at_reserve = set()  # (key, model) pairs left at the reserve
        self._hits = {}
        self._paid = {}
        self._responses = os.path.join(root, "responses")
        os.makedirs(self._responses, exist_ok=True)

    @property
    def stats(self):
        return {"hits": dict(self._hits), "paid": dict(self._paid)}

    def get(self, key):
        try:
            with open(os.path.join(self._responses, key + ".json"), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def put(self, key, model, resp):
        stored = {
            "content": resp.choices[0].message.content,
            "finish_reason": resp.choices[0].finish_reason,
            "total_tokens": getattr(getattr(resp, "usage", None), "total_tokens", 0) or 0,
        }
        save_json_atomic(os.path.join(self._responses, key + ".json"), stored)
        self.count_paid(model)

    def count_paid(self, model):
        self._paid[model] = self._paid.get(model, 0) + 1

    def record_hit(self, model):
        self._hits[model] = self._hits.get(model, 0) + 1


def rebuild(stored):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=stored["content"]),
            finish_reason=stored["finish_reason"],
        )],
        usage=SimpleNamespace(total_tokens=stored["total_tokens"]),
    )


def usable(request, resp):
    """Worth replaying: content that isn't empty and, for a JSON-mode call, parses. A reply cut
    off at max_tokens is kept: production trims and shows it, so the eval must not re-roll it."""
    content = resp.choices[0].message.content or ""
    if not content.strip():
        return False
    if (request.get("response_format") or {}).get("type") == "json_object":
        try:
            json.loads(content)
        except ValueError:
            return False
    return True


def remaining_requests(headers):
    try:
        return int(headers.get(REMAINING_HEADER))
    except (TypeError, ValueError):
        return None


def reserve_client_factory(cache, pool, reserve, make_client=_default_client_factory):
    """A GroqAdapter client_factory whose create() reads the requests a key has left today
    and benches that key for the model once it is down to reserve. When every key is benched,
    the adapter raises LLMUnavailable and install()'s wrapper stops the run. A key already
    under the reserve when the run starts is found after one call."""
    def factory(api_key):
        raw = make_client(api_key).chat.completions.with_raw_response

        def create(model, **request):
            resp = raw.create(model=model, **request)
            left = remaining_requests(resp.headers)
            if left is not None and left <= reserve:
                pool.retire(api_key, cooldown_seconds=BENCH_SECONDS, model=model)
                cache.at_reserve.add((api_key, model))
            return resp.parse()
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return factory


def install(adapter, cache, use_cache=True):
    original = adapter._create

    def wrapper(model, est_tokens, **request):
        key = request_key(model, request)
        if use_cache:
            stored = cache.get(key)
            if stored is not None:
                cache.record_hit(model)
                return rebuild(stored)
        try:
            resp = original(model, est_tokens, **request)
        except LLMUnavailable:
            cache.stopped = _out_message(cache, model)
            raise
        except Exception as e:
            if _is_rate_limit(e):
                cache.stopped = _out_message(cache, model)
            else:
                cache.count_paid(model)  # e.g. a billed 400: counted, not cached
            raise
        if usable(request, resp):
            cache.put(key, model, resp)
        else:
            cache.count_paid(model)
        return resp

    adapter._create = wrapper


def _out_message(cache, model):
    if any(m == model for _, m in cache.at_reserve):
        return "Groq keys at the production reserve for %s" % model
    return "Groq keys out for %s" % model
