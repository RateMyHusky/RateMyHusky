import pytest
import server


def _arg(fn, qs, *args):
    with server.app.test_request_context("/?" + qs):
        return fn(*args)


def test_int_arg_clamps_and_defaults():
    assert _arg(server.int_arg, "limit=0", "limit", 20, 1, 100) == 1
    assert _arg(server.int_arg, "limit=-5", "limit", 20, 1, 100) == 1
    assert _arg(server.int_arg, "limit=999999", "limit", 20, 1, 100) == 100
    assert _arg(server.int_arg, "limit=abc", "limit", 20, 1, 100) == 20
    assert _arg(server.int_arg, "", "limit", 20, 1, 100) == 20


def test_float_arg_rounds_so_near_values_share_a_cache_key():
    assert _arg(server.float_arg, "r=3.0001", "r", 0.0, 0.0, 5.0) == 3.0
    assert _arg(server.float_arg, "r=3.5", "r", 0.0, 0.0, 5.0) == 3.5
    assert _arg(server.float_arg, "r=nan", "r", 0.0, 0.0, 5.0) == 0.0
    assert _arg(server.float_arg, "r=99", "r", 0.0, 0.0, 5.0) == 5.0


def test_search_text_strips_wildcards_and_caps_length():
    assert server.search_text("100%_match") == "100match"
    assert server.search_text("a b c d e f g h") == "a b c d e f"
    assert len(server.search_text("x" * 500)) == server.SEARCH_MAX_CHARS


def test_catalog_limit_zero_is_not_a_500(monkeypatch):
    monkeypatch.setattr(server, "query_one", lambda *a, **k: {"cnt": 0})
    monkeypatch.setattr(server, "query", lambda *a, **k: [])
    monkeypatch.setattr(server, "data_version", lambda: 0)
    client = server.app.test_client()
    for path in ("/api/professors-catalog?limit=0&page=-3", "/api/courses-catalog?limit=0"):
        assert client.get(path).status_code == 200


def _served_limits(monkeypatch, rows=0):
    """The LIMIT each catalog page query ran with, for a catalog of `rows` rows."""
    limits = []
    monkeypatch.setattr(server, "query_one", lambda *a, **k: {"cnt": rows})
    monkeypatch.setattr(server, "query", lambda sql, params=(), **k: limits.append(params[-2]) or [])
    monkeypatch.setattr(server, "data_version", lambda: 0)
    server._cache.clear()
    return limits


@pytest.mark.parametrize("endpoint", ["professors-catalog", "courses-catalog"])
def test_only_the_sitemaps_request_gets_the_whole_catalog(monkeypatch, endpoint):
    limits = _served_limits(monkeypatch, rows=20000)
    client = server.app.test_client()
    # Filtered, sorted, later pages and in-between sizes are each built from scratch, so they're capped.
    for qs in ("limit=10000&sort=rating", "limit=10000&minRating=1.5", "limit=10000&page=2",
               "limit=101", "limit=9999"):
        client.get(f"/api/{endpoint}?{qs}")
    # limit=101 and limit=9999 are both the 100-row page, so the second is a cache hit.
    assert limits == [server.CACHEABLE_PAGE_LIMIT] * 4
    # Made-up sorts fall back to alpha, so they are the sitemap's request.
    for qs in ("limit=10000&page=1", "limit=10000&sort=x1", "limit=10000&sort=x2"):
        client.get(f"/api/{endpoint}?{qs}")
    assert limits[4:] == [server.CATALOG_FULL_LIMIT]
    server._cache.clear()


@pytest.mark.parametrize("endpoint", ["professors-catalog", "courses-catalog"])
def test_every_catalog_page_served_is_cached(monkeypatch, endpoint):
    limits = _served_limits(monkeypatch)
    client = server.app.test_client()
    for _ in range(2):
        client.get(f"/api/{endpoint}?limit=10000&sort=rating")
        client.get(f"/api/{endpoint}?limit=10000")
    pages = [k for k in server._cache if not k.endswith(":ranking_prior")]   # the rating sort's shared prior
    assert len(limits) == 2 and len(pages) == 2
    server._cache.clear()


@pytest.mark.parametrize("endpoint", ["professors-catalog", "courses-catalog"])
def test_pages_past_the_end_share_the_last_pages_cache_entry(monkeypatch, endpoint):
    _served_limits(monkeypatch)
    client = server.app.test_client()
    for page in (1, 2, 50, 100000):
        assert client.get(f"/api/{endpoint}?page={page}").get_json()["page"] == 1
    assert len(server._cache) == 1
    server._cache.clear()


@pytest.mark.parametrize("endpoint, param", [("professors-catalog", "maxReviews"),
                                             ("courses-catalog", "dept")])
def test_made_up_catalog_filters_only_push_out_other_catalog_pages(monkeypatch, endpoint, param):
    _served_limits(monkeypatch)
    server._catalog_cache_keys.clear()
    monkeypatch.setattr(server, "CATALOG_CACHE_MAX", 5)
    server.cache_set("prof_full:alice-smith", {"identity": {"slug": "alice-smith"}})
    server.cache_set(server.SITEMAP_PROFESSORS_KEY, {"professors": []})
    server.cache_set(server.SITEMAP_COURSES_KEY, {"courses": []})
    client = server.app.test_client()
    for n in range(15):
        server.limiter.reset()
        assert client.get(f"/api/{endpoint}?{param}={n}").status_code == 200
    assert server.cache_get("prof_full:alice-smith") is not None
    assert server.cache_get(server.SITEMAP_PROFESSORS_KEY) is not None
    assert server.cache_get(server.SITEMAP_COURSES_KEY) is not None
    pages = [k for k in server._cache if ":profcat:" in k or ":coursecat:" in k]
    assert len(pages) == 2 + 5   # the sitemap's two, then only the newest five
    server._cache.clear()
    server._catalog_cache_keys.clear()


def test_unknown_sorts_share_alphas_cache_entry(monkeypatch):
    monkeypatch.setattr(server, "query_one", lambda *a, **k: {"cnt": 0})
    monkeypatch.setattr(server, "query", lambda *a, **k: [])
    monkeypatch.setattr(server, "data_version", lambda: 0)
    server._cache.clear()
    client = server.app.test_client()
    for sort in ("alpha", "x1", "x2"):
        client.get(f"/api/professors-catalog?sort={sort}")
        client.get(f"/api/courses-catalog?sort={sort}")
    assert len(server._cache) == 2
    server._cache.clear()


@pytest.mark.parametrize("typed, searched", [
    ("cs 3100", "cs3100"),
    ("CS  3100", "cs3100"),
    ("math 1341 calc", "math1341calc"),
    ("intro to cs", "introtocs"),
    ("3100", "3100"),
    ("Object-Oriented", "objectoriented"),
    ("master’s", "masters"),
    ("'—", ""),
])
def test_course_search_text_is_squashed(typed, searched):
    assert server.course_search_text(typed) == searched


def _course_like_params(monkeypatch, path):
    seen = []
    monkeypatch.setattr(server, "query", lambda sql, params=(): seen.append(params) or [])
    monkeypatch.setattr(server, "query_one", lambda sql, params=(): {"cnt": 0, "total": 0})
    monkeypatch.setattr(server, "data_version", lambda: 0)
    server._cache.clear()
    server.limiter.reset()
    assert server.app.test_client().get(path, headers={"User-Agent": "Mozilla/5.0"}).status_code == 200
    return [p for params in seen for p in params if isinstance(p, str) and "%" in p]


@pytest.mark.parametrize("path", ["/api/search?type=Course&q=cs%203100",
                                  "/api/courses-catalog?q=cs%203100"])
def test_spaced_course_code_reaches_the_like_unspaced(monkeypatch, path):
    likes = _course_like_params(monkeypatch, path)
    assert likes and all("cs 3100" not in p for p in likes)
    assert any("cs3100" in p for p in likes)


def test_professor_search_keeps_its_spaces(monkeypatch):
    # Only course searches join: a professor query like "li 2" isn't a course code.
    assert server.search_text("cs 3100") == "cs 3100"


def _course_catalog(monkeypatch, qs, rows):
    seen = []
    monkeypatch.setattr(server, "query", lambda sql, params=(): seen.append(" ".join(sql.split())) or rows)
    monkeypatch.setattr(server, "query_one", lambda sql, params=(): {"cnt": len(rows)})
    monkeypatch.setattr(server, "data_version", lambda: 0)
    server._cache.clear()
    server.limiter.reset()
    resp = server.app.test_client().get("/api/courses-catalog?" + qs, headers={"User-Agent": "Mozilla/5.0"})
    assert resp.status_code == 200
    return resp.get_json(), seen


def test_course_catalog_rows_carry_the_rating_count(monkeypatch):
    row = {"code": "CS3100", "name": "PDI 2", "department": "Computer Science", "avg_rating": 3.456, "num_ratings": 41}
    out, _ = _course_catalog(monkeypatch, "", [row])
    assert out["courses"][0]["numRatings"] == 41


def test_course_catalog_has_a_most_rated_sort(monkeypatch):
    _, seen = _course_catalog(monkeypatch, "sort=ratings", [])
    assert any("ORDER BY num_ratings DESC NULLS LAST" in s for s in seen)


def _course_queries(monkeypatch, path):
    seen = []
    monkeypatch.setattr(server, "query", lambda sql, params=(): seen.append((" ".join(sql.split()), list(params))) or [])
    monkeypatch.setattr(server, "query_one", lambda sql, params=(): {"cnt": 0})
    monkeypatch.setattr(server, "data_version", lambda: 0)
    server._cache.clear()
    server.limiter.reset()
    assert server.app.test_client().get(path, headers={"User-Agent": "Mozilla/5.0"}).status_code == 200
    return seen


def test_course_relevance_compares_the_code_unspaced():
    _, params = server.course_relevance("cs35")
    assert params == ["cs35%", "cs35%", "%cs35%"]


@pytest.mark.parametrize("path", ["/api/search?type=Course&q=cs%2035", "/api/courses-catalog?q=cs%2035"])
def test_course_searches_rank_by_relevance_with_params_in_order(monkeypatch, path):
    [(sql, params)] = _course_queries(monkeypatch, path)
    tier_params = server.course_relevance("cs35")[1]
    tier = server.course_relevance("cs35")[0]
    assert f"ORDER BY {' '.join(tier.split())}," in sql
    assert "replace(search_text, ' ', '') LIKE" in sql
    # WHERE's LIKE, then the tiers, then the paging.
    assert params[:4] == ["%cs35%", *tier_params]


def test_course_catalog_without_a_query_keeps_the_plain_sort(monkeypatch):
    [(sql, _)] = _course_queries(monkeypatch, "/api/courses-catalog?sort=ratings")
    assert "CASE WHEN" not in sql


@pytest.mark.parametrize("path", ["/api/search?type=Course&q=a%27", "/api/search?q=a%27"])
def test_a_query_that_folds_to_one_character_never_reaches_the_database(monkeypatch, path):
    assert _course_like_params(monkeypatch, path) == []


def test_course_relevance_title_tiers_keep_plus_and_hash():
    sql, _ = server.course_relevance("c++")
    assert sql.count("'[^a-z0-9+#]'") == 2


def test_professor_search_gates_on_the_joined_fold_not_per_word(monkeypatch):
    seen = []
    monkeypatch.setattr(server, "query", lambda sql, params=None: seen.append(params) or [])
    monkeypatch.setattr(server, "_approved_aliases", lambda: {})
    assert server._professor_search("a'") == []
    assert seen == []
    server._professor_search("j lee")
    assert "%j%" in seen[0] and "%lee%" in seen[0]


def test_a_hyphenated_word_alias_expansion_reaches_the_like_folded(monkeypatch):
    assert "hsiao-an" in server._WORD_ALIAS["justin"]
    seen = []
    monkeypatch.setattr(server, "query", lambda sql, params=None: seen.append(params) or [])
    monkeypatch.setattr(server, "_approved_aliases", lambda: {})
    server._professor_search("justin")
    assert "%hsiaoan%" in seen[0] and "%hsiao-an%" not in seen[0]
