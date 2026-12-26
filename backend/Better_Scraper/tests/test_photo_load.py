import os, sys
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__) + "/.."))

import photo_load as pl


def test_approved_rows_filters():
    p = [{"slug": "a", "new_url": "u1", "auto_reject": ""}, {"slug": "b", "new_url": "u2", "auto_reject": "shared_image"},
         {"slug": "c", "new_url": "u3", "auto_reject": ""}, {"slug": "d", "new_url": "u4", "auto_reject": ""}]
    p.append({"slug": "e", "new_url": "u5", "auto_reject": ""})
    ok, unreviewed = pl.approved_rows(p, {"c": "u3"}, {"d": "u4"}, {"a": "u1", "c": "u3", "d": "u4"})
    assert ([r["slug"] for r in ok], [r["slug"] for r in unreviewed]) == (["a"], ["e"])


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
    assert [r["slug"] for r in pl.refilter(rows, rejects, {"c": "https://x/c.jpg", "b": "https://x/other.jpg"})] == ["b"]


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
    assert (tmp_path / "undone_slugs.txt").read_text() == "a\n"


INV = {"image_url": "https://x/o.jpg"}


def test_drop_stale_keeps_a_photo_changed_since_the_proposal():
    rows = [{"slug": s, "new_url": "https://x/n.jpg", "old_url": o}
            for s, o in (("same", "https://x/o.jpg"), ("swapped", "https://x/older.jpg"),
                         ("got-one", ""), ("merged", "https://x/o.jpg"))]
    ok, changed, gone = pl.drop_stale(rows, {"same": INV, "swapped": INV, "got-one": INV})
    assert ([r["slug"] for r in ok], changed, gone) == (["same"], ["swapped", "got-one"], ["merged"])


def test_prepare_stops_without_rejects_file(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(pl, "OUT", str(tmp_path))
    monkeypatch.setattr(pl, "REJECTS", str(tmp_path / "rejects.json"))
    pl.write_csv(str(tmp_path / "proposed.csv"), [], ["slug"])
    with pytest.raises(SystemExit, match="rejects.json"):
        pl.prepare()


class _Db:
    """professors as {slug: [image_url, focus_x, focus_y]}, with commit and rollback."""
    def __init__(self, rows): self.rows, self.saved = rows, {k: list(v) for k, v in rows.items()}
    def cursor(self): return self
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def close(self): pass
    def commit(self): self.saved = {k: list(v) for k, v in self.rows.items()}
    def rollback(self): self.rows = {k: list(v) for k, v in self.saved.items()}
    def fetchone(self): return self.found
    def execute(self, sql, p):
        if sql == pl.FOCUS_SQL:
            self.found = tuple(self.rows[p[0]][1:]) if p[0] in self.rows else None
            return
        row = self.rows.get(p[3])
        self.rowcount = int(row is not None and (row[0] or None) == p[4])
        if self.rowcount:
            row[:] = p[:3]


def _setup_load(tmp_path, monkeypatch, db, slugs):
    import pipeline.db
    out = str(tmp_path)
    for name, f in (("OUT", ""), ("LOADS", "loads"), ("REJECTS", "rejects.json"), ("APPROVED", "approved.csv"),
                    ("APPROVED_FOCUS", "approved_focus.csv"), ("FOCUS_REVIEW", "focus_review.csv")):
        monkeypatch.setattr(pl, name, os.path.join(out, f) if f else out)
    monkeypatch.setattr(pl, "_backup", lambda path: None)
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    monkeypatch.setattr(pipeline.db, "connect", lambda: db)
    (tmp_path / "rejects.json").write_text("{}")
    pl.write_csv(os.path.join(out, "inventory.csv"),
                 [{"slug": s, "image_url": db.rows[s][0], "focus_x": 1, "focus_y": 2} for s in slugs],
                 ["slug", "image_url", "focus_x", "focus_y"])
    new = {s: f"https://x/{s}-new.jpg" for s in slugs}
    pl.write_csv(pl.APPROVED, [{"slug": s, "image_url": new[s], "old_url": db.rows[s][0], "source_page": f"https://x/{s}"}
                               for s in slugs], ["name", "image_url", "source_page", "slug", "old_url"])
    pl.write_csv(pl.APPROVED_FOCUS, [{"image_url": u, "focus_x": 40, "focus_y": 20} for u in new.values()],
                 ["image_url", "focus_x", "focus_y"])
    pl.write_csv(pl.FOCUS_REVIEW, [], ["image_url", "reason"])


def _load_dir(tmp_path):
    return str(next((tmp_path / "loads").iterdir()))


def test_undo_restores_the_focus_the_row_had_at_apply_time(tmp_path, monkeypatch):
    db = _Db({"a": ["https://x/a.jpg", 70.0, 60.0], "b": ["", None, None]})
    _setup_load(tmp_path, monkeypatch, db, ["a", "b"])
    pl.apply()
    assert db.rows["a"][0] == "https://x/a-new.jpg" and db.rows["b"][0] == "https://x/b-new.jpg"
    assert {r["source_page"] for r in pl.read_csv(os.path.join(_load_dir(tmp_path), "sources.csv"))} == {
        "https://x/a", "https://x/b"}
    pl.undo(_load_dir(tmp_path), {"a"})
    assert [float(v) if i else v for i, v in enumerate(db.rows["a"])] == ["https://x/a.jpg", 70.0, 60.0]
    assert db.rows["b"][0] == "https://x/b-new.jpg"          # --only leaves the rest of the load alone


def test_crash_after_commit_can_be_undone(tmp_path, monkeypatch):
    import pytest
    db = _Db({"a": ["https://x/a.jpg", 70.0, 60.0]})
    _setup_load(tmp_path, monkeypatch, db, ["a"])
    with monkeypatch.context() as m:
        m.setattr(pl.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        with pytest.raises(OSError):
            pl.apply()
    assert db.saved["a"][0] == "https://x/a-new.jpg"
    pl.undo(_load_dir(tmp_path))
    assert db.saved["a"][0] == "https://x/a.jpg"


def test_plan_names_photos_that_failed_to_download(tmp_path, monkeypatch, capsys):
    db = _Db({"a": ["https://x/a.jpg", 1, 2]})
    _setup_load(tmp_path, monkeypatch, db, ["a"])
    pl.write_csv(pl.FOCUS_REVIEW, [{"image_url": "https://x/a-new.jpg", "reason": "fetch_failed"}], ["image_url", "reason"])
    assert pl._plan()[0] == []
    assert "download failed, re-run the focus step (1): a" in capsys.readouterr().out


def test_backup_keeps_the_password_off_the_command_line(tmp_path, monkeypatch):
    import io, pipeline.db
    calls = []

    class Dump:
        def __init__(self, args, **kw):
            calls.append((args, kw["env"]))
            self.stdout = io.BytesIO(b"x" * 5000)
        def wait(self): return 0

    monkeypatch.setattr(pipeline.db, "database_url", lambda: "postgresql://u:s3cret@h/db")
    monkeypatch.setattr(pl, "PG_DUMP", __file__)
    monkeypatch.setattr(pl.subprocess, "Popen", Dump)
    pl._backup(str(tmp_path / "b.gz"))
    args, env = calls[0]
    assert "s3cret" not in " ".join(args) and env["PGPASSWORD"] == "s3cret" and env["PGSSLMODE"] == "require"
