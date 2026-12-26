from prof_aliases import MERGED_SLUGS, WORD_ALIAS, load_merges, rmp_link_key
from professor_full import _resolve_professor

ROWS = load_merges()

def test_177_pairs_162_merges_15_teaching_only():
    assert len(ROWS) == 177 and len(MERGED_SLUGS) == 162

def test_each_loser_once_and_no_loser_is_a_survivor():
    losers = [r["loser_slug"] for r in ROWS if r["loser_slug"]]
    assert len(losers) == len(set(losers))
    assert not set(losers) & {r["survivor_slug"] for r in ROWS}

def test_unproven_pair_is_left_out():
    assert not any("minh hai nguyen" in r["old_name"].lower() for r in ROWS)

def test_known_pairs():
    assert MERGED_SLUGS["larry-ginsberg"] == "laurance-ginsberg"
    assert MERGED_SLUGS["w-d-kay"] == "william-kay"
    assert MERGED_SLUGS["becky-rosengaus"] == "rebeca-rosengaus-nurko"   # chain flattened
    assert MERGED_SLUGS["rebeca-rosengaus"] == "rebeca-rosengaus-nurko"
    assert MERGED_SLUGS["constantin-takacks"] == "constantin-takacs"
    assert MERGED_SLUGS["bob-powers"] == "robert-powers"
    assert MERGED_SLUGS["rachel-villari"] == "rachel-larsen"   # name change

def _catalog_query(slugs):
    def query_one(sql, params):
        if "WHERE slug" in sql and params[0] in slugs:
            return {"slug": params[0]}
        return None
    return query_one

def test_every_merged_slug_resolves_to_its_survivor():   # includes punctuated w-d-kay
    q = _catalog_query(set(MERGED_SLUGS.values()))
    for old, survivor in MERGED_SLUGS.items():
        assert _resolve_professor(old, q)["slug"] == survivor

def test_live_slug_wins_over_the_map():
    q = _catalog_query({"larry-ginsberg", "laurance-ginsberg"})   # before the merge runs
    assert _resolve_professor("larry-ginsberg", q)["slug"] == "larry-ginsberg"

def test_old_rmp_name_links_to_the_survivor():
    assert rmp_link_key("Larry Ginsberg") == ("laurance ginsberg", "manual")

def test_old_rmp_name_of_a_name_change_links_to_the_survivor():
    assert rmp_link_key("Rachel Villari") == ("rachel larsen", "manual")

def test_merges_do_not_widen_word_search():
    assert "larry" not in WORD_ALIAS and "lawson" not in WORD_ALIAS

def test_mixed_case_old_slug_keeps_the_live_page_before_the_merge():
    q = _catalog_query({"larry-ginsberg", "laurance-ginsberg"})
    assert _resolve_professor("Larry-Ginsberg", q)["slug"] == "larry-ginsberg"

def test_mixed_case_old_slug_reaches_the_survivor_after_the_merge():
    q = _catalog_query({"laurance-ginsberg"})
    assert _resolve_professor("Larry-Ginsberg", q)["slug"] == "laurance-ginsberg"
