"""The shared name normaliser and the in-memory catalog Ask resolves names against
(rag/name_catalog.py)."""
from rag.name_catalog import build_catalog, load_catalog, name_words, title_words

CAT = build_catalog(
    [{"slug": "olin-guha", "name": "Olin Guha", "name_key": "olin guha", "department": "Khoury",
      "total_reviews": 30},
     {"slug": "charles-cox-iii", "name": "Charles Cox III", "name_key": "charles cox iii"},
     {"slug": "silvio-amir-alves-moreira", "name": "Silvio Amir",
      "name_key": "silvio amir alves moreira"},
     {"slug": "elena-strange", "name": "Elena Strange", "name_key": "elena strange"},
     {"slug": "peng-xu", "name": "Peng Xu", "name_key": "peng xu"}],
    [{"code": "DS 2000", "name": "Data Science"},
     {"code": "DS3000", "name": "Foundations of Data Science"},
     {"code": "CS3500", "name": "Object-Oriented Design"}],
    # Approved nicknames as review_agent writes them: one first-name word (only this row
    # makes "elle" Elena Strange).
    [{"alias_key": "elle", "slug": "elena-strange"},
     {"alias_key": "nobody", "slug": "not-in-catalog"}],
)


def test_name_words_drop_titles_and_suffixes():
    assert name_words("Proffesor Charles Cox III") == ["charles", "cox"]
    assert name_words("Dr. O'Neil") == ["oneil"]
    assert name_words("Jr.") == ["jr"]                  # a suffix alone is still a word
    assert name_words(None) == [] and name_words("") == []


def test_a_misspelled_title_goes_only_in_front_of_a_name():
    assert name_words("Proffesor Gold") == ["gold"]
    assert name_words("Dr Proffesor Gold") == ["gold"]
    # A surname that only looks like a title is a name, after a first name or on its own.
    assert name_words("Cory Doctorow") == ["cory", "doctorow"]
    assert name_words("Doctorow") == ["doctorow"]
    assert name_words("Prof. Teicher") == ["teicher"]


def test_a_catalog_name_keeps_title_like_words():
    # Only typed text drops titles: a catalog name is a name.
    assert name_words("Teacher Prosser", typed=False) == ["teacher", "prosser"]


def test_title_words_split_on_dashes():
    assert title_words("Object-Oriented Design") == ["object", "oriented", "design"]


def test_catalog_indexes_suffixes_middle_names_and_aliases():
    assert CAT.by_surname["cox"] == {"charles-cox-iii"} and "iii" not in CAT.by_surname
    assert CAT.by_full["charles cox"] == {"charles-cox-iii"}
    assert CAT.by_full["silvio moreira"] == {"silvio-amir-alves-moreira"}     # name_key
    assert CAT.by_full["silvio amir"] == {"silvio-amir-alves-moreira"}        # shown name
    # prof_aliases.ALIAS_MAP names find the professor whose name_key they map to.
    assert CAT.by_full["laney strange"] == {"elena-strange"}
    assert CAT.by_full["peter xu"] == {"peng-xu"}
    assert CAT.by_full["elle strange"] == {"elena-strange"}                    # approved nickname
    assert CAT.by_nickname["elle"] == {"elena-strange"} and "nobody" not in CAT.by_nickname
    assert "elle" in CAT.parts["elena-strange"]
    assert "nobody here" not in CAT.by_full
    assert CAT.by_first["olin"] == {"olin-guha"}
    assert set(CAT.parts["silvio-amir-alves-moreira"]) == {"silvio", "amir", "alves", "moreira"}


def test_catalog_entities():
    guha = CAT.professors["olin-guha"]
    assert (guha.kind, guha.id, guha.department, guha.total_reviews) == \
        ("professor", "olin-guha", "Khoury", 30)
    ds = CAT.courses["DS2000"]
    assert (ds.kind, ds.id, ds.name) == ("course", "DS2000", "Data Science")
    assert CAT.by_title["data science"] == {"DS2000"}
    assert CAT.by_title["object oriented design"] == {"CS3500"}


def test_site_help_names_has_what_site_help_reads():
    names = CAT.site_help_names()
    assert {"guha", "cox"} <= names["surnames"] and "iii" not in names["surnames"]
    assert "olin guha" in names["full_names"] and "DS2000" in names["codes"]
    assert "foundations of data science" in names["titles"]
    assert "data science" in names["titles"] and "data science" not in names["title_parts"]


def test_load_catalog_reads_only_approved_aliases():
    seen = []

    def query_fn(sql, params=()):
        seen.append(sql)
        if "professors_catalog" in sql:
            return [{"slug": "olin-guha", "name": "Olin Guha", "name_key": "olin guha"}]
        return []
    cat = load_catalog(query_fn)
    assert any("professor_aliases" in s and "status = 'approved'" in s for s in seen)
    assert "olin-guha" in cat.professors


def test_a_name_two_professors_go_by_is_both_of_them():
    # RMP lists Peng Xu as "Peter Xu" and Xun Xu as "Peter (Xun) Xu": "Peter Xu" is either.
    cat = build_catalog([{"slug": "peng-xu", "name": "Peng Xu", "name_key": "peng xu"},
                         {"slug": "xun-xu", "name": "Xun Xu", "name_key": "xun xu"}], [])
    assert cat.by_full["peter xu"] == {"peng-xu", "xun-xu"}
    assert cat.by_full["peter xun xu"] == {"xun-xu"}


def test_alias_map_skips_a_name_key_two_professors_share():
    # "peter xu" maps to "peng xu"; with two professors keyed "peng xu" it can't pick one.
    cat = build_catalog([{"slug": "peng-xu", "name": "Peng Xu", "name_key": "peng xu"},
                         {"slug": "peng-xu-2", "name": "Peng Xu", "name_key": "peng xu"}], [])
    assert "peter xu" not in cat.by_full
