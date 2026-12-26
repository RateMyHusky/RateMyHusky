"""Build OUT/review.html: side-by-side old/new photos, with a reject box per proposed change.

Run from backend/: python Better_Scraper/photo_review_page.py
Open review.html, tick the wrong-person photos and placeholders, press "Export rejects",
and save the downloaded rejects.json into OUT, replacing the old one. It also lists every card
on the page as reviewed; photo_load.py prepare takes only reviewed photos. Ticks are kept in the
browser, so reopening the same page shows them again.
The full operator sequence and limits are in the build_photo_queue.py docstring.
"""
import html
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

from photo_inventory import OUT, REVIEWED, is_rejected, read_csv

PROFILE = "https://ratemyhusky.com/professors/"

CSS = """
body { font-family: system-ui, sans-serif; margin: 16px; color: #222; background: #fafafa; }
a { color: #b8293b; }
button { font-size: 16px; padding: 8px 14px; }
.top { position: sticky; top: 0; background: #fafafa; padding: 8px 0; border-bottom: 1px solid #ccc; z-index: 1; }
.card { display: flex; gap: 16px; background: #fff; border: 1px solid #ddd; padding: 12px; margin: 12px 0; }
.card.rej { background: #fdeaea; border-color: #b8293b; }
.pic { width: 160px; }
.pic img { width: 160px; height: 160px; object-fit: contain; display: block; background: #eee; }
.info div { margin: 2px 0; }
.label { font-weight: bold; }
"""

JS = """
const existing = JSON.parse(document.getElementById('existing').textContent);
const reviewed = JSON.parse(document.getElementById('reviewed').textContent);
const boxes = Array.from(document.querySelectorAll('input.rej'));
const store = 'photo-review-' + document.body.dataset.build;
const saved = JSON.parse(localStorage.getItem(store) || '{}');
const boxKey = b => b.dataset.slug + ' ' + b.dataset.url;
boxes.forEach(b => { if (boxKey(b) in saved) b.checked = saved[boxKey(b)]; });
function exportRejects() {
  const out = Object.assign({}, existing);
  // Unticked boxes first, so clearing one card can't remove a reject another card adds.
  [...boxes].sort((a, b) => a.checked - b.checked).forEach(b => {
    const slug = b.dataset.slug, url = b.dataset.url, saved = JSON.parse(b.dataset.saved);
    let urls = (out[slug] || []).filter(u => b.checked || !saved.includes(u));
    if (b.checked && !urls.includes(url)) urls.push(url);
    if (urls.length) out[slug] = urls; else delete out[slug];
    reviewed[slug] = Array.from(new Set([...(reviewed[slug] || []), url]));
  });
  out._reviewed = reviewed;
  const blob = new Blob([JSON.stringify(out, null, 2)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'rejects.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  return out;
}
function refresh() {
  boxes.forEach(b => b.closest('.card').classList.toggle('rej', b.checked));
  document.getElementById('nrej').textContent = boxes.filter(b => b.checked).length;
}
boxes.forEach(b => b.addEventListener('change', () => {
  saved[boxKey(b)] = b.checked;
  localStorage.setItem(store, JSON.stringify(saved));
  refresh();
}));
document.getElementById('export').addEventListener('click', exportRejects);
refresh();
"""


def _e(v):
    return html.escape(str(v or ""), quote=True)


def _pic(label, url):
    if not url:
        return f'<div class="pic"><div class="label">{label}</div><div>none</div></div>'
    return (f'<div class="pic"><div class="label">{label}</div>'
            f'<img src="{_e(url)}" loading="lazy" alt="{label}"></div>')


def _card(r, rejects, inventory):
    slug, url = r.get("slug", ""), r.get("new_url", "")
    stored = rejects.get(slug) or []
    stored = [stored] if isinstance(stored, str) else stored
    saved = [u for u in stored if is_rejected({slug: [u]}, slug, url)]   # may differ from url by size
    checked = " checked" if saved else ""
    lines = [f'<div><a href="{PROFILE}{_e(slug)}" target="_blank" rel="noopener">{_e(r.get("name"))}</a></div>',
             f'<div>Reason: {_e(r.get("reason"))}</div>',
             f'<div>Stage: {_e(r.get("stage"))}</div>']
    prof = inventory.get(slug) or {}
    for label, value in (("Department", prof.get("department")), ("College", prof.get("college")),
                         ("Confidence", r.get("confidence")), ("Source tier", r.get("source_tier")),
                         ("Date evidence", r.get("date_evidence"))):
        if value:
            lines.append(f'<div>{label}: {_e(value)}</div>')
    lines += [f'<div>Old year: {_e(r.get("old_year")) or "unknown"}</div>',
              f'<div>New year: {_e(r.get("new_year")) or "unknown"}</div>']
    page = r.get("source_page")
    if page and urlsplit(page).scheme in ("http", "https"):
        lines.append(f'<div><a href="{_e(page)}" target="_blank" rel="noopener">Source page</a></div>')
    elif page:
        lines.append(f'<div>Source page: {_e(page)}</div>')
    for flag in filter(None, (r.get("flags") or "").split(";")):
        lines.append(f'<div>Flag: {_e(flag)}</div>')
    lines.append(f'<div><label><input type="checkbox" class="rej" data-slug="{_e(slug)}" '
                 f'data-saved="{_e(json.dumps(saved))}" data-url="{_e(url)}"{checked}> Reject this photo</label></div>')
    return (f'<div class="card">{_pic("Old", r.get("old_url"))}{_pic("New", url)}'
            f'<div class="info">{"".join(lines)}</div></div>')


def _json_script(element_id, urls_by_slug):
    data = json.dumps({slug: [v] if isinstance(v, str) else list(v) for slug, v in urls_by_slug.items()})
    return (f'<script id="{element_id}" type="application/json">' + data.replace("<", "\\u003c") + '</script>')


def build_review_html(rows, rejects, inventory=None, reviewed=None):
    inventory = inventory or {}
    cards = [r for r in rows if not r.get("auto_reject")]
    n_auto = len(rows) - len(cards)
    build = datetime.now(timezone.utc).isoformat()
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Photo review</title>'
            f'<style>{CSS}</style></head><body data-build="{build}">'
            f'<div class="top"><div>{len(cards)} cards to review</div>'
            f'<div>{n_auto} auto-rejected rows left out</div>'
            f'<div><span id="nrej">0</span> ticked to reject</div>'
            f'<button id="export">Export rejects</button></div>'
            f'{"".join(_card(r, rejects, inventory) for r in cards)}'
            f'{_json_script("existing", rejects)}{_json_script("reviewed", reviewed or {})}'
            f'<script>{JS}</script></body></html>')


def main():
    rows = read_csv(os.path.join(OUT, "proposed.csv"))
    path = os.path.join(OUT, "rejects.json")
    rejects = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    reviewed = rejects.pop(REVIEWED, {})
    inventory = {r["slug"]: r for r in read_csv(os.path.join(OUT, "inventory.csv"))}
    out = os.path.join(OUT, "review.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(build_review_html(rows, rejects, inventory, reviewed))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
