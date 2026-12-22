"""Disk cache and daily paid-call cap for the eval's Groq calls.

install() wraps GroqAdapter._create so a rerun never pays for the same request twice and
the eval stops at daily_cap paid calls per model per UTC day."""
import hashlib
import json
import os
from datetime import datetime, timezone
from types import SimpleNamespace

from rag.eval.eval_common import save_json_atomic
from rag.llm_adapter import LLMUnavailable, _is_rate_limit


def request_key(model, request):
    blob = json.dumps({"model": model, "request": request}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class CallCache:
    def __init__(self, root, daily_cap=300, now_fn=lambda: datetime.now(timezone.utc)):
        self.root = root
        self.daily_cap = daily_cap
        self.now_fn = now_fn
        self.stopped = None
        self._hits = {}
        self._paid = {}
        self._responses = os.path.join(root, "responses")
        self._calls = os.path.join(root, "calls.jsonl")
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
        self.log_paid(key, model)

    def log_paid(self, key, model):
        """Count a billed attempt against the daily cap without caching it."""
        line = {"ts": self.now_fn().isoformat(), "model": model, "key": key}
        with open(self._calls, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
        self._paid[model] = self._paid.get(model, 0) + 1

    def paid_today(self, model):
        today = self.now_fn().astimezone(timezone.utc).date().isoformat()
        n = 0
        try:
            with open(self._calls, encoding="utf-8") as f:
                for raw in f:
                    if not raw.strip():
                        continue
                    try:
                        row = json.loads(raw)
                    except ValueError:
                        continue  # torn last line from an interrupted write
                    if row.get("model") == model and str(row.get("ts", "")).startswith(today):
                        n += 1
        except FileNotFoundError:
            pass
        return n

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


def install(adapter, cache, use_cache=True):
    original = adapter._create

    def wrapper(model, est_tokens, **request):
        key = request_key(model, request)
        if use_cache:
            stored = cache.get(key)
            if stored is not None:
                cache.record_hit(model)
                return rebuild(stored)
        if cache.paid_today(model) >= cache.daily_cap:
            cache.stopped = "daily cap reached for %s" % model
            raise LLMUnavailable(cache.stopped)
        try:
            resp = original(model, est_tokens, **request)
        except LLMUnavailable:
            cache.stopped = "Groq keys out for %s" % model
            raise
        except Exception as e:
            if _is_rate_limit(e):
                cache.stopped = "Groq keys out for %s" % model
            else:
                cache.log_paid(key, model)  # e.g. a billed 400: counts toward the cap, not cached
            raise
        cache.put(key, model, resp)
        return resp

    adapter._create = wrapper
