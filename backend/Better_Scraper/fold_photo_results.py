"""
Professor photo refresh, stage 4: fold agent result files into changes.csv, then
check every proposed image (status, type, size, hashes) into proposed.csv.

Usage:
    python fold_photo_results.py fold
    python fold_photo_results.py check

Files under output_data/photo_refresh/: batches/<id>.json + <id>.result.json,
queue_state.json, changes.csv, rejects.json ({slug: [url, ...]}, from the review page),
hash_cache.json (url -> facts), proposed.csv.
The full operator sequence and limits are in the build_photo_queue.py docstring.
"""

import argparse
import glob
import hashlib
import io
import json
import os
import re
import socket
import sys
import time
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlsplit
from datetime import timezone
from email.utils import parsedate_to_datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.abspath(os.path.join(_HERE, ".."))
for _p in (_HERE, _BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PIL import Image  # noqa: E402

from pipeline.names import normalize_name, upgrade_image_url  # noqa: E402
from photo_inventory import AGE_CUTOFF, OUT, UNDATED_FLOOR, is_rejected, load_applied, load_rejects, photo_year, read_csv, url_key, write_csv  # noqa: E402,F401
from photo_refresh import CHANGES_FIELDS, fetch_all, get_with_backoff  # noqa: E402
from photo_research import is_plausible_photo_url  # noqa: E402
from photo_scrape import make_session  # noqa: E402
from pipeline.safe_fetch import UnsafeAddress, guard_session, public_addresses  # noqa: E402

AGENT_FIELDS = CHANGES_FIELDS + ["photo_date", "date_evidence", "confidence", "source_tier"]
FACT_FIELDS = ["http_status", "content_type", "last_modified", "md5", "ahash", "w", "h", "size"]
PROPOSED_FIELDS = AGENT_FIELDS + FACT_FIELDS + ["flags", "auto_reject"]

_YEAR_RE = re.compile(r"\d{4}")


def _year(text):
    m = _YEAR_RE.search(str(text or ""))
    return int(m.group()) if m else None


def accept_result(item, result):
    url = (result.get("image_url") or "").strip()
    if not url:
        return False, "empty"
    if not is_plausible_photo_url(url):
        return False, "implausible"
    current = item.get("current_url") or ""
    if current and url_key(url) == url_key(current):
        return False, "same_as_current"
    if item.get("mode") == "missing":
        return True, "ok"
    if result.get("date_evidence") not in ("url", "page"):
        return False, "not_newer"
    new_year = _year(result.get("photo_date"))
    cur_year = _year(item.get("current_year"))
    floor = cur_year + 1 if cur_year is not None else UNDATED_FLOOR
    if new_year is None or new_year < floor:
        return False, "not_newer"
    url_year = photo_year(url)
    if url_year is None:
        return (False, "not_newer") if result["date_evidence"] == "url" else (True, "ok")
    if url_year < floor:   # uploaded too early, whatever the page says
        return False, "not_newer"
    return True, "ok"


def _fold(batch_id, items, results):
    if len(items) != len(results) or any(
            normalize_name(i["name"]) != normalize_name(r.get("name", ""))
            for i, r in zip(items, results)):
        raise ValueError(batch_id)
    rows, reasons = [], Counter()
    for item, r in zip(items, results):
        ok, why = accept_result(item, r)
        reasons[why] += 1
        if not ok:
            continue
        new_year = _year(r.get("photo_date"))
        raw_url = r["image_url"].strip()
        new_url = upgrade_image_url(raw_url)
        rows.append({
            "slug": item["slug"], "name": item["name"],
            "old_url": item.get("current_url") or "", "new_url": new_url,
            "source_page": r.get("source_page") or "",
            "old_year": item.get("current_year", ""),
            "new_year": "" if new_year is None else new_year,
            "reason": item["mode"], "stage": "agent",
            "photo_date": r.get("photo_date") or "",
            "date_evidence": r.get("date_evidence") or "",
            "confidence": r.get("confidence") or "",
            "source_tier": r.get("source_tier") or "",
            "fallback_url": raw_url if raw_url != new_url else "",
        })
    return rows, reasons


def fold_batch(batch_id, items, results):
    return _fold(batch_id, items, results)[0]


def image_facts(raw):
    facts = {"md5": hashlib.md5(raw).hexdigest(), "ahash": "", "w": 0, "h": 0, "size": len(raw)}
    try:
        im = Image.open(io.BytesIO(raw))
        facts["w"], facts["h"] = im.size
        px = list(im.convert("L").resize((16, 16)).tobytes())
        avg = sum(px) / len(px)
        facts["ahash"] = "".join("1" if p > avg else "0" for p in px)
    except Exception:
        facts["w"] = facts["h"] = 0
        facts["ahash"] = ""
    return facts


def shared_hash_rejects(new, current):
    """index into new -> reason. An image (same md5, or same non-empty ahash) proposed for
    more than one person, or already another person's current photo, is "shared_image". The
    same image as the person's own current photo is "same_as_current". Each row is judged on
    its own image, so one slug's other rows never count as another person."""
    owners = defaultdict(set)
    for r in current + new:
        for key in ("md5", "ahash"):
            if r.get(key):
                owners[(key, r[key])].add(r["slug"])
    out = {}
    for i, r in enumerate(new):
        keys = [(k, r[k]) for k in ("md5", "ahash") if r.get(k)]
        others = set().union(*(owners[k] for k in keys)) - {r["slug"]}
        if others:
            out[i] = "shared_image"
        elif any(c["slug"] == r["slug"] and any(c.get(k) == r[k] for k, _ in keys) for c in current):
            out[i] = "same_as_current"
    return out


def _http_date(text):
    try:
        when = parsedate_to_datetime(text)
    except Exception:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


THUMB_SIDE = 320   # short side of the site's thumbnails (photo_thumbs.SHORT_SIDE)


def flags_for(facts, current_facts):
    flags = []
    if facts.get("size", 0) < 8000:
        flags.append("small_file")
    w, h = facts.get("w", 0), facts.get("h", 0)
    if min(w, h) < 120:
        flags.append("small_dims")
    if min(w, h) > 0 and max(w, h) / min(w, h) > 2.2:
        flags.append("odd_aspect")
    cur_side = min((current_facts or {}).get("w", 0), (current_facts or {}).get("h", 0))
    if min(w, h) < min(cur_side, THUMB_SIDE):
        flags.append("smaller_than_current")
    new_lm = _http_date(facts.get("last_modified"))
    cur_lm = _http_date((current_facts or {}).get("last_modified"))
    if new_lm and cur_lm and new_lm < cur_lm:
        flags.append("older_than_current")
    return flags


def _load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def _save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def cmd_fold():
    batches = os.path.join(OUT, "batches")
    state_path = os.path.join(OUT, "queue_state.json")
    state = _load_json(state_path, {})
    rejects = load_rejects(os.path.join(OUT, "rejects.json"))
    changes_path = os.path.join(OUT, "changes.csv")
    changes = read_csv(changes_path) if os.path.exists(changes_path) else []
    applied = load_applied(OUT)
    have = {r["slug"] for r in changes
            if r["stage"] == "agent" and not is_rejected(applied, r["slug"], r["new_url"])}

    for result_path in sorted(glob.glob(os.path.join(batches, "*.result.json"))):
        bid = os.path.basename(result_path)[:-len(".result.json")]
        batch_path = os.path.join(batches, bid + ".json")
        if state.get(bid) in ("done", "orphan"):
            continue
        if not os.path.exists(batch_path):   # the queue was rebuilt while its agent ran
            state[bid] = "orphan"
            print(f"{bid}: ORPHAN (its batch file is gone; result ignored)")
            continue
        try:
            results = _load_json(result_path, [])
            rows, reasons = _fold(bid, _load_json(batch_path, []), results)
        except (ValueError, TypeError, AttributeError, KeyError):
            state[bid] = "bad"
            print(f"{bid}: BAD (count, name order or shape mismatch)")
            continue
        total = sum(reasons.values())
        rows = [r for r in rows if not is_rejected(rejects, r["slug"], r["new_url"]) and r["slug"] not in have]
        changes += rows
        have |= {r["slug"] for r in rows}
        state[bid] = "done"
        detail = ", ".join(f"{k}={v}" for k, v in sorted(reasons.items()) if k != "ok")
        print(f"{bid}: {len(rows)}/{total} ({detail})")
        unsearched = sum(r.get("searched") is False for r in results)
        if unsearched:
            print(f"  {unsearched} not searched (budget ran out); the next queue build picks them up")
    write_csv(changes_path, changes, AGENT_FIELDS)
    _save_json(state_path, state)


MAX_BYTES = 10 * 1024 * 1024
MAX_SECONDS = 60


def is_safe_fetch_url(url, resolve=socket.getaddrinfo):
    """http(s) only, and every address the host resolves to must be globally routable."""
    parts = urlsplit(url or "")
    # URL parsers disagree on the host when there is a backslash or a user name.
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or "\\" in url or "@" in parts.netloc):
        return False
    try:
        return bool(public_addresses(parts.hostname, parts.port or 443, resolve))
    except (OSError, ValueError, UnsafeAddress):
        return False


def read_capped(resp, cap, seconds=MAX_SECONDS):
    """(bytes, exceeded): stream the body, stopping once it passes cap bytes. Raises
    TimeoutError after seconds. read1 returns after one network read, so a server that
    trickles bytes can't hold it past the deadline the way a full-chunk read would."""
    buf, deadline = b"", time.monotonic() + seconds
    while chunk := resp.raw.read1(65536, decode_content=True):
        buf += chunk
        if len(buf) > cap:
            return buf, True
        if time.monotonic() > deadline:
            raise TimeoutError(f"body took over {seconds} seconds")
    return buf, False


MAX_HOPS = 3


def fetch_facts_one(session, url, resolve=socket.getaddrinfo):
    """Facts for one image url. Follows up to MAX_HOPS redirects by hand, checking every hop
    with is_safe_fetch_url. {"status": None, "unsafe": True} for an unsafe url or hop."""
    try:
        for hop in range(MAX_HOPS + 1):
            if not is_safe_fetch_url(url, resolve):
                return {"status": None, "unsafe": True}
            resp = get_with_backoff(session, url, stream=True, allow_redirects=False)
            location = resp.headers.get("Location")
            if resp.status_code in (301, 302, 303, 307, 308) and location:
                resp.close()
                if hop == MAX_HOPS:
                    return {"status": 310, "content_type": "", "last_modified": "",
                            "md5": "", "ahash": "", "w": 0, "h": 0, "size": 0}
                url = urljoin(url, location)
                continue
            break
        ctype = resp.headers.get("Content-Type", "")
        facts = {"status": resp.status_code, "content_type": ctype,
                 "last_modified": resp.headers.get("Last-Modified", ""),
                 "md5": "", "ahash": "", "w": 0, "h": 0, "size": 0}
        if resp.status_code == 200 and ctype.lower().startswith("image/"):
            body, too_big = read_capped(resp, MAX_BYTES)
            if too_big:
                facts.update(size=len(body), too_large=True)
            else:
                facts.update(image_facts(body))
        resp.close()
        return facts
    except UnsafeAddress:
        return {"status": None, "unsafe": True}
    except Exception:
        return {"status": None}


def _fetch_facts(urls, cache, cache_path):
    """Fill cache; return the set of urls refused as unsafe."""
    session = guard_session(make_session())
    unsafe = set()

    def fetch_one(url):
        return fetch_facts_one(session, url)

    todo = sorted(u for u in set(urls) if u not in cache)
    for i in range(0, len(todo), 200):
        for url, facts in fetch_all(todo[i:i + 200], fetch_one).items():
            if facts.get("unsafe"):
                unsafe.add(url)
            elif facts["status"] is not None and facts["status"] != 429 and facts["status"] < 500:
                cache[url] = facts
        _save_json(cache_path, cache)
        print(f"{min(i + 200, len(todo))}/{len(todo)} fetched", flush=True)
    return unsafe


def _is_usable(facts):
    return bool(facts and facts["status"] == 200 and not facts.get("too_large")
                and facts["content_type"].lower().startswith("image/"))


def cmd_check():
    inventory = read_csv(os.path.join(OUT, "inventory.csv"))
    rejects = load_rejects(os.path.join(OUT, "rejects.json"))
    applied = load_applied(OUT)
    changes = [r for r in read_csv(os.path.join(OUT, "changes.csv"))
               if not is_rejected(rejects, r["slug"], r["new_url"])
               and not is_rejected(applied, r["slug"], r["new_url"])]
    now = {r["slug"]: r["image_url"] for r in inventory}
    stale = [r for r in changes if r["slug"] in now and now[r["slug"]] != r["old_url"]]
    if stale:
        print(f"Dropped {len(stale)} proposals whose professor's photo changed since: "
              + ", ".join(r["slug"] for r in stale))
        changes = [r for r in changes if r not in stale]

    cache_path = os.path.join(OUT, "hash_cache.json")
    cache = _load_json(cache_path, {})
    current_url = {r["slug"]: r["image_url"] for r in inventory if r["image_url"]}
    unsafe = _fetch_facts([r["new_url"] for r in changes] + list(current_url.values()), cache, cache_path)

    # A full-size original that isn't usable may still have the thumbnail the page linked: swap it in.
    thumbs = set()
    retry = [i for i, r in enumerate(changes) if r.get("fallback_url") and
             r["new_url"] in cache and not _is_usable(cache[r["new_url"]])]
    if retry:
        unsafe |= _fetch_facts([changes[i]["fallback_url"] for i in retry], cache, cache_path)
        for i in retry:
            if _is_usable(cache.get(changes[i]["fallback_url"])):
                changes[i] = dict(changes[i], new_url=changes[i]["fallback_url"])
                thumbs.add(i)

    new_rows = [{"slug": r["slug"], **cache.get(r["new_url"], {})} for r in changes]
    cur_rows = [{"slug": s, **cache.get(u, {})} for s, u in current_url.items()]
    shared = shared_hash_rejects(new_rows, cur_rows)

    out, rejected, flagged = [], Counter(), Counter()
    for i, r in enumerate(changes):
        f = cache.get(r["new_url"])
        if f is None:
            row = dict(r, http_status="", flags="",
                       auto_reject="unsafe_url" if r["new_url"] in unsafe else "fetch_failed")
        else:
            reject = ""
            if f["status"] != 200:
                reject = "http_error"
            elif f.get("too_large"):
                reject = "too_large"
            elif not f["content_type"].lower().startswith("image/"):
                reject = "not_image"
            elif i in shared:
                reject = shared[i]
            flags = [] if reject else flags_for(f, cache.get(current_url.get(r["slug"], "")))
            if i in thumbs and not reject:
                flags.append("thumbnail")
            row = dict(r, http_status=f["status"], content_type=f["content_type"],
                       last_modified=f["last_modified"], md5=f["md5"], ahash=f["ahash"],
                       w=f["w"], h=f["h"], size=f["size"],
                       flags=";".join(flags), auto_reject=reject)
            flagged.update(flags)
        if row["auto_reject"]:
            rejected[row["auto_reject"]] += 1
        out.append(row)
    write_csv(os.path.join(OUT, "proposed.csv"), out, PROPOSED_FIELDS)
    print(f"proposed: {len(out)}")
    print("auto_reject:", dict(rejected))
    print("flags:", dict(flagged))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fold", "check"])
    args = ap.parse_args()
    cmd_fold() if args.cmd == "fold" else cmd_check()


if __name__ == "__main__":
    main()
