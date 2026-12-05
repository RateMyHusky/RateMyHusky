"""The catalog Ask resolves names against, held in memory, and the one way a name is turned
into words for it.

Every part of Ask that compares a typed name with a catalog name goes through name_words
(people) or title_words (course titles), so "Prof. Charles Cox III" and the catalog's
"Charles Cox III" can't be split into words two different ways. The catalog keeps each
professor and course once, as an Entity, and indexes them by the words a question can use:
full name, surname, first name, every word of the name and of its name_key (which holds
middle names), approved nicknames and the static aliases in prof_aliases, course code and
whole course title. rag.name_resolver reads these indexes; nothing here guesses.
"""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

from pipeline.names import search_fold
from prof_aliases import ALIAS_MAP, WORD_ALIAS, WORD_ALIAS_SOURCES

# Words a question puts before a name ("Prof Guha"); dropped from typed names only.
TITLE_WORDS = ("professor", "prof", "dr", "doctor", "mr", "mrs", "ms", "mx", "instructor",
               "teacher")
# A word alias is a nickname for everyone with its first name ("chris" -> Christopher) only
# when at least this many professors' ALIAS_MAP entries make the same swap. One person's
# alias ("katherine zhang" -> Zhiyuan Zhang) stands for that person alone.
NICKNAME_MIN_SOURCES = 2
# Name suffixes: the surname is the word before ("John Smith Jr." is a Smith).
NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_DASHES = re.compile(r"[-/–—]")


def _is_title(word):
    if word in TITLE_WORDS:
        return True
    # A misspelled title ("proffesor"); short words are too easy to land near one.
    return len(word) >= 5 and any(SequenceMatcher(None, word, t).ratio() >= 0.8
                                  for t in TITLE_WORDS if len(t) >= 5)


def name_words(text, typed=True):
    """The folded words of a person's name, without a trailing suffix ("Jr.", "III") while
    more than one word is left. typed (a name from a question or the classifier): title
    words go too, misspelled ones included ("Proffesor Gold" -> ["gold"])."""
    words = [w for w in (search_fold(t) for t in str(text or "").split()) if w]
    if typed:
        words = [w for w in words if not _is_title(w)]
    while len(words) > 1 and words[-1] in NAME_SUFFIXES:
        words.pop()
    return words


def title_words(text):
    """The folded words of a course title, hyphens and slashes as breaks."""
    return search_fold(_DASHES.sub(" ", text or "")).split()


def squash_code(code):
    """A course code as the catalog keys it: "cs 3500" -> "CS3500"."""
    return re.sub(r"\s+", "", str(code or "")).upper()


@dataclass(frozen=True)
class Entity:
    kind: str                   # "professor" | "course"
    id: str                     # slug, or the squashed upper-case course code
    name: str
    department: str = ""
    name_key: str | None = None
    total_reviews: int | None = None


@dataclass
class Catalog:
    professors: dict = field(default_factory=dict)      # slug -> Entity
    courses: dict = field(default_factory=dict)         # code -> Entity
    by_full: dict = field(default_factory=dict)         # "first last" / whole name / alias -> slugs
    by_surname: dict = field(default_factory=dict)      # surname -> slugs
    by_first: dict = field(default_factory=dict)        # first name -> slugs
    by_part: dict = field(default_factory=dict)         # any word of a name or name_key -> slugs
    by_nickname: dict = field(default_factory=dict)     # an approved one-word nickname -> slugs
    parts: dict = field(default_factory=dict)           # slug -> every word of name and name_key
    by_title: dict = field(default_factory=dict)        # whole title words -> codes
    word_aliases: dict = field(default_factory=dict)    # a name word -> the words it stands for
    # a word alias -> the only slugs it may stand for; a word not here is a nickname for all
    word_alias_scope: dict = field(default_factory=dict)
    _site_help: dict | None = None

    def site_help_names(self):
        """The names entity_mentions.site_help_hits and mentions() read: "surnames",
        "full_names", "codes", "titles" and "title_parts" (entity_mentions._title_phrases),
        and "title_max_words" (the longest title, in words)."""
        if self._site_help is None:
            from rag import entity_mentions     # entity_mentions reads this module's words
            titles, parts = set(), set()
            for course in self.courses.values():
                whole, title_parts = entity_mentions._title_phrases(course.name)
                parts |= title_parts
                if whole:
                    titles.add(whole)
            self._site_help = {
                "surnames": set(self.by_surname), "full_names": set(self.by_full),
                "codes": set(self.courses), "titles": titles, "title_parts": parts - titles,
                "title_max_words": max((len(t.split()) for t in titles), default=0),
            }
        return self._site_help


def _add(index, key, slug):
    if key:
        index.setdefault(key, set()).add(slug)


def _another_first_name(cat, word, slug, surnames=None):
    """word stands for slug's first name: a name part, and with each of surnames (when
    given) a full name."""
    if word not in cat.parts[slug]:
        cat.parts[slug] += (word,)
        _add(cat.by_part, word, slug)
    for surname in (surnames or {}).get(slug, ()):
        _add(cat.by_full, f"{word} {surname}", slug)


def build_catalog(professors, courses, aliases=(), word_aliases=None):
    """A Catalog from catalog rows: professors (slug, name, name_key, department,
    total_reviews), courses (code, name) and approved nicknames (alias_key, slug: one
    first-name word as review_agent writes them, or a whole name). The static aliases in
    prof_aliases.ALIAS_MAP apply to every catalog; word_aliases (a name word -> the first
    names it stands for, prof_aliases.WORD_ALIAS) make each such word a name part of the
    professors with one of those first names; as a full name it is tried only after the
    exact one (name_resolver._full), so "greg aloupis" is Greg Aloupis before Gregory.
    A word that comes from fewer than NICKNAME_MIN_SOURCES ALIAS_MAP entries
    (prof_aliases.WORD_ALIAS_SOURCES) stands only for those entries' professors: "katherine"
    is Zhiyuan Zhang, not every Zhiyuan."""
    cat = Catalog(word_aliases=dict(word_aliases or {}))
    by_key, surnames = {}, {}
    for row in professors or []:
        slug = row.get("slug")
        shown = name_words(row.get("name"), typed=False)
        if not slug or not shown:
            continue
        key = name_words(row.get("name_key"), typed=False) or shown
        cat.professors[slug] = Entity("professor", slug, row.get("name") or "",
                                      row.get("department") or "", row.get("name_key"),
                                      row.get("total_reviews"))
        cat.parts[slug] = tuple(dict.fromkeys(shown + key))
        for word in cat.parts[slug]:
            _add(cat.by_part, word, slug)
        by_key.setdefault(" ".join(key), set()).add(slug)
        surnames[slug] = tuple(dict.fromkeys((shown[-1], key[-1])))
        for words in (shown, key):
            _add(cat.by_surname, words[-1], slug)
            if len(words) >= 2:
                _add(cat.by_first, words[0], slug)
                _add(cat.by_full, f"{words[0]} {words[-1]}", slug)
                _add(cat.by_full, " ".join(words), slug)
    for alias, canonical in ALIAS_MAP.items():
        for slug in by_key.get(" ".join(name_words(canonical, typed=False)), ()):
            _add(cat.by_full, " ".join(name_words(alias, typed=False)), slug)
    for row in aliases or []:
        slug = row.get("slug")
        words = name_words(row.get("alias_key"), typed=False)
        if slug not in cat.professors or not words:
            continue
        if len(words) == 1:
            _another_first_name(cat, words[0], slug, surnames)
            _add(cat.by_nickname, words[0], slug)
        else:
            _add(cat.by_full, " ".join(words), slug)
    for word in cat.word_aliases:
        sources = WORD_ALIAS_SOURCES.get(word) or ()
        if 0 < len(sources) < NICKNAME_MIN_SOURCES:
            cat.word_alias_scope[word] = frozenset(
                slug for name in sources
                for slug in by_key.get(" ".join(name_words(name, typed=False)), ()))
    for word, firsts in cat.word_aliases.items():
        scope = cat.word_alias_scope.get(word)
        for first in sorted(firsts):
            for slug in sorted(cat.by_first.get(first, ())):
                if scope is None or slug in scope:
                    _another_first_name(cat, word, slug)
    for row in courses or []:
        code = squash_code(row.get("code"))
        if not code:
            continue
        cat.courses[code] = Entity("course", code, row.get("name") or code)
        _add(cat.by_title, " ".join(title_words(row.get("name"))), code)
    return cat


def load_catalog(query_fn):
    """The Catalog from the database: professors_catalog, course_catalog and the approved
    professor_aliases. Reads only."""
    return build_catalog(
        query_fn("SELECT slug, name, name_key, department, total_reviews "
                 "FROM professors_catalog", ()),
        query_fn("SELECT code, name FROM course_catalog", ()),
        query_fn("SELECT alias_key, slug FROM professor_aliases WHERE status = 'approved'", ()),
        WORD_ALIAS)
