import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_load as pl


def test_approved_rows_filters():
    p = [{"slug": "a", "new_url": "u1", "auto_reject": ""}, {"slug": "b", "new_url": "u2", "auto_reject": "shared_image"},
         {"slug": "c", "new_url": "u3", "auto_reject": ""}, {"slug": "d", "new_url": "u4", "auto_reject": ""}]
    assert [r["slug"] for r in pl.approved_rows(p, {"c": "u3"}, {"d"})] == ["a"]


def test_build_load_joins_focus_and_drops_no_face():
    approved = [{"slug": "a", "new_url": "https://x/a-300x300.jpg"}, {"slug": "b", "new_url": "https://x/b.jpg"}]
    inv = {"a": {"image_url": "https://x/old.jpg", "focus_x": "50", "focus_y": "30"}, "b": {"image_url": "", "focus_x": "", "focus_y": ""}}
    focus = {"https://x/a.jpg": (48.5, 31.4), "https://x/b.jpg": (50.0, 30.0)}
    updates, undo = pl.build_load(approved, inv, focus, no_face_urls={"https://x/b.jpg"})
    assert updates == [("https://x/a-300x300.jpg", 48.5, 31.4, "a", "https://x/old.jpg")]
    assert undo == [{"slug": "a", "old_url": "https://x/old.jpg", "old_focus_x": "50", "old_focus_y": "30", "new_url": "https://x/a-300x300.jpg"}]


def test_build_load_missing_photo_guard_is_null():
    updates, _ = pl.build_load([{"slug": "b", "new_url": "https://x/b.jpg"}],
                               {"b": {"image_url": "", "focus_x": "", "focus_y": ""}}, {"https://x/b.jpg": (50.0, 30.0)}, set())
    assert updates[0][4] is None


def test_build_load_skips_rows_without_focus():
    updates, undo = pl.build_load([{"slug": "a", "new_url": "https://x/a.jpg"}],
                                  {"a": {"image_url": "", "focus_x": "", "focus_y": ""}}, {}, set())
    assert updates == [] and undo == []


def test_update_sql_guards_old_url():
    assert "IS NOT DISTINCT FROM" in pl.UPDATE_SQL and "WHERE slug=%s" in pl.UPDATE_SQL


def test_refilter_drops_late_rejects_and_applied():
    rows = [{"slug": "a", "new_url": "https://x/a.jpg"}, {"slug": "b", "new_url": "https://x/b.jpg"},
            {"slug": "c", "new_url": "https://x/c.jpg"}]
    rejects = {"a": {pl.url_key("https://x/a-300x300.jpg")}}
    assert [r["slug"] for r in pl.refilter(rows, rejects, {"c"})] == ["b"]


def test_check_focus_fresh(tmp_path):
    import pytest
    review, focus = tmp_path / "review.csv", tmp_path / "focus.csv"
    with pytest.raises(SystemExit):
        pl.check_focus_fresh(str(review), str(focus))
    focus.write_text("x"); review.write_text("x")
    os.utime(focus, (200, 200)); os.utime(review, (100, 100))
    with pytest.raises(SystemExit):
        pl.check_focus_fresh(str(review), str(focus))
    os.utime(review, (300, 300))
    pl.check_focus_fresh(str(review), str(focus))


def test_undo_rows_only_applied():
    rows = [{"slug": "a"}, {"slug": "b"}]
    assert pl.undo_rows(rows, {"b"}) == [{"slug": "b"}]


def test_undo_params_empty_to_none():
    r = {"slug": "a", "old_url": "", "old_focus_x": "", "old_focus_y": "", "new_url": "https://x/n.jpg"}
    assert pl.undo_params(r) == (None, None, None, "a", "https://x/n.jpg")
    r = {"slug": "a", "old_url": "https://x/o.jpg", "old_focus_x": "50", "old_focus_y": "30", "new_url": "n"}
    assert pl.undo_params(r) == ("https://x/o.jpg", "50", "30", "a", "n")


def test_ambiguous_slugs_lists_updates_with_ambiguous_photos():
    updates = [("https://x/a-300x300.jpg", 1, 2, "a", None), ("https://x/b.jpg", 1, 2, "b", None)]
    assert pl.ambiguous_slugs(updates, {"https://x/a.jpg"}) == ["a"]
    assert pl.ambiguous_slugs(updates, set()) == []


def test_undo_prints_follow_up_steps(tmp_path, monkeypatch, capsys):
    import pipeline.db

    class Cur:
        rowcount = 1
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params): pass

    class Conn:
        def cursor(self): return Cur()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass

    (tmp_path / "applied_slugs.txt").write_text("a\n")
    pl.write_csv(str(tmp_path / "UNDO.csv"),
                 [{"slug": "a", "old_url": "", "old_focus_x": "", "old_focus_y": "", "new_url": "https://x/a.jpg"}],
                 pl.UNDO_FIELDS)
    monkeypatch.setattr(pipeline.db, "connect", lambda: Conn())
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    pl.undo(str(tmp_path))
    out = capsys.readouterr().out
    assert "pipeline.run" in out and "photo_thumbs.py --refresh" in out
    assert "applied_slugs.txt" in out
