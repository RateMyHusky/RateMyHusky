import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_review_page as rp

ROWS = [{"slug": "jane-doe", "name": "Jane <Doe>", "old_url": "https://x/o.jpg", "new_url": "https://x/n.jpg",
         "source_page": "https://x/p", "old_year": "2016", "new_year": "2024", "reason": "updated", "stage": "refetch",
         "flags": "small", "auto_reject": ""},
        {"slug": "bad", "name": "Bad", "old_url": "", "new_url": "https://x/b.jpg", "source_page": "", "old_year": "",
         "new_year": "", "reason": "missing", "stage": "agent", "flags": "", "auto_reject": "shared_image"}]


def test_review_html_escapes_and_lists_cards():
    h = rp.build_review_html(ROWS, {})
    assert "Jane &lt;Doe&gt;" in h and "https://x/n.jpg" in h and "https://ratemyhusky.com/professors/jane-doe" in h
    assert "·" not in h and "#b8293b" in h
    assert 'data-slug="bad"' not in h          # auto-rejected rows are left out of the review cards


def test_review_html_prechecks_existing_rejects():
    h = rp.build_review_html(ROWS[:1], {"jane-doe": "https://x/n.jpg"})
    assert 'data-url="https://x/n.jpg" checked' in h
    assert "checked>" not in rp.build_review_html(ROWS[:1], {"jane-doe": ["https://x/other.jpg"]})
    assert 'checked' in rp.build_review_html(ROWS[:1], {"jane-doe": ["https://x/o2.jpg", "https://x/n-300x300.jpg"]}).split("<script")[0]


def test_card_lists_the_saved_rejects_that_ticked_it():
    h = rp.build_review_html(ROWS[:1], {"jane-doe": ["https://x/other.jpg", "https://x/n-300x300.jpg"]})
    assert 'data-saved="[&quot;https://x/n-300x300.jpg&quot;]"' in h   # unticking removes these on export
    assert 'data-saved="[]"' in rp.build_review_html(ROWS[:1], {})


def test_source_link_only_for_http():
    row = dict(ROWS[0], source_page="javascript:alert(1)")
    h = rp.build_review_html([row], {})
    assert 'href="javascript' not in h and "javascript:alert(1)" in h
    assert 'href="https://x/p"' in rp.build_review_html(ROWS[:1], {})


def test_existing_rejects_embedded_as_lists():
    h = rp.build_review_html(ROWS[:1], {"a": "https://x/a.jpg", "b": ["https://x/b.jpg"]})
    assert '{"a": ["https://x/a.jpg"], "b": ["https://x/b.jpg"]}' in h


def test_card_shows_identity_context_one_per_line():
    inv = {"jane-doe": {"department": "Chem <Bio>", "college": "Science"}}
    row = dict(ROWS[0], stage="agent", confidence="high", source_tier="dept", date_evidence="page")
    h = rp.build_review_html([row], {}, inv)
    for line in ("Department: Chem &lt;Bio&gt;", "College: Science", "Confidence: high",
                 "Source tier: dept", "Date evidence: page"):
        assert f"<div>{line}</div>" in h
    assert "Department:" not in rp.build_review_html(ROWS[:1], {})


def test_every_card_counts_as_reviewed_and_earlier_reviews_are_kept():
    h = rp.build_review_html(ROWS, {}, reviewed={"old-one": ["https://x/z.jpg"]})
    assert '<script id="reviewed" type="application/json">{"old-one": ["https://x/z.jpg"]}</script>' in h
    assert "out._reviewed = reviewed" in h
