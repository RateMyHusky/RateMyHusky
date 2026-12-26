import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import build_photo_queue as bq


def row(slug, url="", year="", college="CSSH", source=""):
    return {"slug": slug, "name": slug.replace("-", " ").title(), "department": "History", "college": college,
            "image_url": url, "photo_year": year, "source_page": source}


def test_select_queue_modes():
    inv = [row("a-none"), row("b-old", "u", 2019), row("c-cut", "u", 2020), row("d-new", "u", 2021),
           row("e-undated-live", "u"), row("f-undated-gone", "u"), row("g-proposed"), row("h-applied")]
    out = {"e-undated-live": "same", "f-undated-gone": "page_gone"}
    q = {i["slug"]: i for i in bq.select_queue(inv, out, {"g-proposed"}, {"h-applied"}, {"a-none": "https://x/p/a"})}
    assert set(q) == {"a-none", "b-old", "c-cut", "f-undated-gone"}
    assert q["a-none"]["mode"] == "missing" and q["a-none"]["existing_source"] == "https://x/p/a"
    assert q["b-old"]["mode"] == "old" and q["b-old"]["current_year"] == 2019
    assert q["f-undated-gone"]["current_year"] == ""


def test_select_queue_coerces_csv_string_year():
    inv = [row("b-old", "u", "2019"), row("d-new", "u", "2021")]
    q = bq.select_queue(inv, {}, set(), set(), {})
    assert [i["slug"] for i in q] == ["b-old"] and q[0]["current_year"] == 2019


def test_select_queue_aliases_exclude_own_name():
    inv = [row("anthony-smith")]
    inv[0]["name"] = "Anthony Smith"
    idx = {"anthony smith": {"anthony smith", "tony smith"}}
    q = bq.select_queue(inv, {}, set(), set(), {}, idx=idx)
    assert q[0]["aliases"] == ["tony smith"]


def test_order_queue_by_views_then_missing_first():
    items = [{"slug": "x", "mode": "old", "name": "X"}, {"slug": "y", "mode": "missing", "name": "Y"},
             {"slug": "z", "mode": "old", "name": "Z"}]
    got = [i["slug"] for i in bq.order_queue(items, {"z": 50, "x": 3, "y": 3})]
    assert got == ["z", "y", "x"]


def test_pack_batches_groups_by_college_keeps_order():
    items = [{"slug": f"s{i}", "college": "Science" if i % 2 else "CSSH"} for i in range(40)]
    batches = bq.pack_batches(items, size=15)
    assert all(len({i["college"] for i in b}) == 1 for _, b in batches)
    assert sorted(i["slug"] for _, b in batches for i in b) == sorted(i["slug"] for i in items)
    assert batches[0][1][0]["slug"] == "s0"            # highest-ranked person is in the first batch
    assert [len(b) for _, b in batches[:2]] == [15, 15]
    assert [bid for bid, _ in batches] == [f"{c}_{n:03d}" for n, c in enumerate(
        ["cssh" if b[0]["college"] == "CSSH" else "science" for _, b in batches])]


def test_pack_batches_college_slug():
    items = [{"slug": "a", "college": "Health Sciences"}]
    assert bq.pack_batches(items)[0][0] == "health_sciences_000"


def test_render_prompt_fills_placeholders():
    t = "IN {BATCH} OUT {RESULT} N {N}\n{SITE}"
    s = bq.render_prompt(t, "khoury_001", "/b.json", "/r.json", "Profile: https://k/<first>-<last>/")
    assert "{" not in s and "khoury_001" in s and "/r.json" in s


def test_render_prompt_leaves_json_braces():
    s = bq.render_prompt('{"a": 1} {BATCH} {RESULT} {N} {SITE}', "b_000", "/b", "/r", "s")
    assert s.startswith('{"a": 1}')


def test_proposed_slugs_drops_auto_rejected_and_human_rejected():
    changes = [{"slug": "a"}, {"slug": "b"}, {"slug": "c"}, {"slug": "d"}]
    proposed = [{"slug": "a", "auto_reject": ""}, {"slug": "b", "auto_reject": "placeholder"}]
    rejects = {"c": "https://x/c.jpg"}
    assert bq.proposed_slugs(changes, proposed, rejects) == {"a", "d"}


def test_pack_batches_start_offsets_counter():
    items = [{"slug": "a", "college": "Khoury"}, {"slug": "b", "college": "Law"}]
    assert [bid for bid, _ in bq.pack_batches(items, start=7)] == ["khoury_007", "law_008"]


def test_next_counter():
    assert bq.next_counter({}) == 0
    assert bq.next_counter({"khoury_003": "done", "law_010": "bad"}) == 11
    assert bq.next_counter({"khoury_003": "done", "law_010": "pending"}) == 11


def test_rebuild_never_reuses_a_dropped_batch_number(tmp_path, monkeypatch):
    import json, photo_inventory as inv
    monkeypatch.setattr(bq, "OUT", str(tmp_path))
    (tmp_path / "cos_sitemap.xml").write_text("")
    batches = tmp_path / "batches"

    def build(*names):
        inv.write_csv(str(tmp_path / "inventory.csv"),
                      [{"slug": n.lower(), "name": n, "department": "", "college": "Law", "image_url": "", "photo_year": ""}
                       for n in names],
                      ["slug", "name", "department", "college", "image_url", "photo_year"])
        bq.main([])
        return sorted(p.stem for p in batches.glob("*.json"))

    assert build("Ann Lee") == ["law_000"]
    assert build() == []            # an empty queue in between must not reset the count
    assert build("Bob Ray") == ["law_001"]
    (batches / "law_000.result.json").write_text("[]")   # the first batch's agent finishes late
    state = json.loads((tmp_path / "queue_state.json").read_text())
    assert bq.unfolded_results(state, str(batches)) == ["law_000"]


def test_stale_ids_keeps_done_and_bad():
    state = {"a_000": "done", "b_001": "pending", "c_002": "bad", "d_003": "queued"}
    assert sorted(bq.stale_ids(state)) == ["b_001", "d_003"]


def test_searched_slugs_reads_done_batches(tmp_path):
    import json
    (tmp_path / "a_000.json").write_text(json.dumps([{"slug": "x"}, {"slug": "y"}]))
    (tmp_path / "b_001.json").write_text(json.dumps([{"slug": "z"}]))
    assert bq.searched_slugs({"a_000": "done", "b_001": "pending"}, str(tmp_path)) == {"x", "y"}


def test_proposed_slugs_with_two_rejected_urls_still_requeues(tmp_path):
    import json, photo_inventory as inv
    p = tmp_path / "rejects.json"
    p.write_text(json.dumps({"c": ["https://x/c1.jpg", "https://x/c2.jpg"]}))
    rejects = inv.load_rejects(str(p))
    assert bq.proposed_slugs([{"slug": "c"}, {"slug": "d"}], [], rejects) == {"d"}


def test_next_counter_counts_result_files(tmp_path):
    (tmp_path / "law_012.result.json").write_text("[]")
    (tmp_path / "law_012.json").write_text("[]")
    assert bq.next_counter({"khoury_003": "done"}, str(tmp_path)) == 13
    assert bq.next_counter({}, str(tmp_path / "missing")) == 0


def test_main_refuses_with_unfolded_result(tmp_path, monkeypatch):
    import json, pytest, photo_inventory as inv
    monkeypatch.setattr(bq, "OUT", str(tmp_path))
    inv.write_csv(str(tmp_path / "inventory.csv"), [], ["slug"])
    (tmp_path / "batches").mkdir()
    (tmp_path / "batches" / "law_001.result.json").write_text("[]")
    (tmp_path / "queue_state.json").write_text(json.dumps({"law_001": "pending"}))
    with pytest.raises(SystemExit, match="fold"):
        bq.main([])


ITEMS = [{"slug": "a"}, {"slug": "b"}, {"slug": "c"}]


def test_filter_queue_shown_only():
    assert [i["slug"] for i in bq.filter_queue(ITEMS, shown={"a", "c"})] == ["a", "c"]


def test_filter_queue_min_views_only():
    got = bq.filter_queue(ITEMS, views={"a": 2, "b": 1}, min_views=2)
    assert [i["slug"] for i in got] == ["a"]


def test_filter_queue_both():
    got = bq.filter_queue(ITEMS, shown={"a", "b"}, views={"a": 5, "b": 1, "c": 9}, min_views=2)
    assert [i["slug"] for i in got] == ["a"]


def test_filter_queue_no_filters_keeps_all():
    assert bq.filter_queue(ITEMS) == ITEMS


def test_main_min_views_without_views_file_errors(tmp_path, monkeypatch):
    import pytest, photo_inventory as inv
    monkeypatch.setattr(bq, "OUT", str(tmp_path))
    inv.write_csv(str(tmp_path / "inventory.csv"), [], ["slug"])
    with pytest.raises(SystemExit, match="views.csv"):
        bq.main(["--min-views", "2"])


def test_searched_slugs_leaves_out_people_the_budget_missed(tmp_path):
    import json
    (tmp_path / "a_000.json").write_text(json.dumps([{"slug": "x"}, {"slug": "y"}, {"slug": "z"}]))
    (tmp_path / "a_000.result.json").write_text(json.dumps([{"searched": True}, {"searched": False}, {}]))
    assert bq.searched_slugs({"a_000": "done"}, str(tmp_path)) == {"x", "z"}


def test_orphan_result_does_not_block_the_queue(tmp_path, monkeypatch):
    import json, fold_photo_results as fr
    monkeypatch.setattr(fr, "OUT", str(tmp_path))
    (tmp_path / "batches").mkdir()
    (tmp_path / "batches" / "law_001.result.json").write_text("[]")
    fr.cmd_fold()
    state = json.loads((tmp_path / "queue_state.json").read_text())
    assert bq.unfolded_results(state, str(tmp_path / "batches")) == []
