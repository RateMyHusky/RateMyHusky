import os
import pytest


@pytest.fixture
def dept_client(monkeypatch):
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    os.environ.setdefault("JWT_SECRET", "test-secret")
    import server
    # Stop the real pool from ever opening a connection during this test.
    monkeypatch.setattr(server, "_get_pool", lambda: (_ for _ in ()).throw(AssertionError("no DB in test")), raising=False)
    monkeypatch.setattr(server, "cache_get", lambda key: None, raising=False)
    monkeypatch.setattr(server, "cache_set", lambda key, data: None, raising=False)

    def fake_query(sql, params=()):
        if "SELECT DISTINCT department" in sql:
            return [{"department": "Computer Science", "college": "Khoury"},
                    {"department": "Economics", "college": "CSSH"}]
        if "GROUP BY department" in sql:
            return [
                {"department": "Computer Science", "cnt": 3, "avg": 4.2},
                {"department": "Economics", "cnt": 1, "avg": 4.25},
            ]
        if "WHERE department = %s" in sql:
            dept = params[0]
            if dept == "Computer Science":
                return [
                    {"name": "Alice Smith", "slug": "alice-smith", "avg_rating": 4.5,
                     "difficulty": 2.1, "would_take_again_pct": 90.0, "total_reviews": 120},
                    {"name": "Bob Jones", "slug": "bob-jones", "avg_rating": 3.8,
                     "difficulty": 3.0, "would_take_again_pct": 70.0, "total_reviews": 45},
                    {"name": "Carol Lee", "slug": "carol-lee", "avg_rating": 3.3,
                     "difficulty": 4.2, "would_take_again_pct": None, "total_reviews": 10},
                ]
            return []
        raise AssertionError(f"unexpected query: {sql}")

    monkeypatch.setattr(server, "query", fake_query, raising=False)
    return server.app.test_client()


def test_departments_hub_list_shape_and_sort_order(dept_client):
    resp = dept_client.get("/api/departments/hub")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["total"] == 2
    # sorted by professorCount desc
    assert [d["slug"] for d in data["departments"]] == ["computer-science", "economics"]
    cs = data["departments"][0]
    assert cs["name"] == "Computer Science"
    assert cs["professorCount"] == 3
    assert cs["avgRating"] == 4.2


def test_department_hub_detail_shape_all_professors_sorted_by_rating_desc(dept_client):
    resp = dept_client.get("/api/departments/computer-science")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["name"] == "Computer Science"
    assert data["slug"] == "computer-science"
    assert data["professorCount"] == 3
    assert data["avgRating"] == 4.2
    assert [p["name"] for p in data["professors"]] == ["Alice Smith", "Bob Jones", "Carol Lee"]
    alice = data["professors"][0]
    assert alice == {
        "name": "Alice Smith", "slug": "alice-smith", "avgRating": 4.5,
        "difficulty": 2.1, "wouldTakeAgainPct": 90.0, "totalRatings": 120,
    }


def test_department_hub_detail_unknown_slug_is_404(dept_client):
    resp = dept_client.get("/api/departments/not-a-real-department")
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Department not found"}


# The catalogs' filter lists change only with a data refresh, so the browser keeps them an hour
# instead of refetching on every catalog visit (each fetch is a Vercel request + middleware run).
@pytest.mark.parametrize("path", ["/api/departments", "/api/course-departments"])
def test_filter_lists_are_browser_cached_for_an_hour(dept_client, monkeypatch, path):
    import server
    fresh = dept_client.get(path)
    assert fresh.status_code == 200
    assert fresh.get_json() == ["Computer Science", "Economics"]
    assert fresh.headers["Cache-Control"] == "public, max-age=3600"
    monkeypatch.setattr(server, "cache_get", lambda key: (
        [("CSSH", "Economics")] if key == "depts_by_college" else ["Economics"]), raising=False)
    cached = dept_client.get(path)
    assert cached.get_json() == ["Economics"]
    assert cached.headers["Cache-Control"] == "public, max-age=3600"


# An empty list (e.g. a college with no rated professors) isn't kept, so it fills in next visit.
@pytest.mark.parametrize("path", ["/api/departments", "/api/course-departments"])
def test_empty_filter_list_is_not_browser_cached(dept_client, monkeypatch, path):
    import server
    monkeypatch.setattr(server, "query", lambda sql, params=(): [], raising=False)
    resp = dept_client.get(path)
    assert resp.status_code == 200
    assert resp.get_json() == []
    assert "max-age" not in resp.headers.get("Cache-Control", "")


def test_departments_filter_by_college_from_one_cache_entry(dept_client, monkeypatch):
    import server
    rows = [("Art", "CAMD"), ("Computer Science", "Khoury"), ("Design", "CAMD"),
            ("Design", "Khoury"), ("Economics", "CSSH"), ("Economics", None)]
    cache, reads = {}, []
    monkeypatch.setattr(server.limiter, "enabled", False)
    monkeypatch.setattr(server, "cache_get", cache.get)
    monkeypatch.setattr(server, "cache_set", cache.__setitem__)
    monkeypatch.setattr(server, "query", lambda sql, params=(): reads.append(sql) or [
        {"department": d, "college": c} for d, c in rows])
    get = lambda college: dept_client.get("/api/departments", query_string={"college": college}).get_json()
    everything = ["Art", "Computer Science", "Design", "Economics"]
    assert get("") == get("All") == everything
    assert get("Khoury") == ["Computer Science", "Design"]
    assert get("Khoury|CAMD") == ["Art", "Computer Science", "Design"]
    assert get("Nowhere") == []
    for n in range(50):   # made-up values used to mint one entry each
        assert get(f"Khoury|junk{n}") == ["Computer Science", "Design"]
    assert len(cache) == 1 and len(reads) == 1


def test_department_slug_is_deterministic_lowercase_and_ampersand():
    from server import department_slug
    assert department_slug("Computer Science") == "computer-science"
    assert department_slug("Counseling & Educational Psych") == "counseling-and-educational-psych"
    assert department_slug("Civil & Environmental Eng") == "civil-and-environmental-eng"


def test_department_slug_collapses_non_alphanumeric_runs_and_trims():
    from server import department_slug
    assert department_slug("  Art, Media & Design!!  ") == "art-media-and-design"
    assert department_slug("Bio/Chem--Eng") == "bio-chem-eng"
    assert department_slug("100% Physics") == "100-physics"


def test_department_slug_is_stable_across_repeated_calls():
    from server import department_slug
    name = "Electrical & Computer Engr"
    assert department_slug(name) == department_slug(name) == "electrical-and-computer-engr"


@pytest.mark.parametrize("name, kept", [
    ("Computer Science", True),
    ("Not Specified", False),
    ("Advisor", False),
    ("Dean of College of Sciences", False),
    ("Dean of Coll of Soc Sci  Huma", False),
    ("Public Administration", True),
])
def test_rmp_placeholders_and_deans_offices_are_not_hub_departments(name, kept):
    import server
    assert server.is_hub_department(name) is kept
