"""The catalog Ask resolves names against, held in memory, and the one way a name is turned
into words for it.

Every part of Ask that compares a typed name with a catalog name goes through name_words
(people) or title_words (course titles), so "Prof. Charles Cox III" and the catalog's
"Charles Cox III" can't be split into words two different ways. The catalog keeps each
professor and course once, as an Entity, and indexes them by the words a question can use:
full name, surname, first name, every word of the name and of its name_key (which holds
middle names), approved nicknames, course code and whole course title. rag.name_resolver
reads these indexes; nothing here guesses.

Nicknames are not a goal. Ask asks for the full name the site lists
(chat_question.NOT_FOUND_BANNER), so nothing here guesses at nicknames. The names it does
know are listed by hand or approved: prof_aliases.ALIAS_MAP (the other names RMP files a
professor under, "Laney Strange"), review-agent-approved aliases, and a typed name that
starts the listed first name ("Chris Wilson"). Don't add matching aimed at nicknames.

Course nicknames are the exception (COURSE_NICKNAMES): a handful of fixed names every
student uses for the same core courses ("fundies 2", "ood"), unlike a professor's
nicknames, which vary by student and can point at the wrong person.
"""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

from pipeline.names import search_fold
from prof_aliases import ALIAS_MAP

# Words a question puts before a name ("Prof Guha"); dropped from typed names only.
TITLE_WORDS = ("professor", "prof", "dr", "doctor", "mr", "mrs", "ms", "mx", "instructor",
               "teacher")
# Name suffixes: the surname is the word before ("John Smith Jr." is a Smith).
NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
_DASHES = re.compile(r"[-/–—]")
# What students call Khoury's core courses, by title_words joined with spaces. A nickname
# with no number ("fundies") is either course, so Ask asks which.
COURSE_NICKNAMES = {
    "fundies": ("CS2500", "CS2510"),
    "fundies 1": ("CS2500",), "fundies1": ("CS2500",), "fundies i": ("CS2500",),
    "fundies one": ("CS2500",),
    "fundies 2": ("CS2510",), "fundies2": ("CS2510",), "fundies ii": ("CS2510",),
    "fundies two": ("CS2510",),
    "ood": ("CS3500",),
    # CS5800 (graduate) is called Algorithms too, so "algo" asks which one.
    "algo": ("CS3000", "CS5800"), "algos": ("CS3000", "CS5800"),
    "discrete": ("CS1800",),
}


def _is_title(word):
    if word in TITLE_WORDS:
        return True
    # A misspelled title ("proffesor"); short words are too easy to land near one.
    return len(word) >= 5 and any(SequenceMatcher(None, word, t).ratio() >= 0.8
                                  for t in TITLE_WORDS if len(t) >= 5)


def is_title(text):
    """One typed word is a title, misspelled ones included ("Prof", "Proffesor"). For a word
    on its own; name_words decides where a title may stand in a name."""
    words = search_fold(text).split()
    return len(words) == 1 and _is_title(words[0])


def name_words(text, typed=True):
    """The folded words of a person's name, without a trailing suffix ("Jr.", "III") while
    more than one word is left. typed (a name from a question or the classifier): title
    words go too ("Prof Guha" -> ["guha"]), and a misspelled one where a title stands, in
    front of the name ("Proffesor Gold" -> ["gold"]). Anywhere else, or on its own, a word
    that only looks like a title is a name: "Cory Doctorow", "Doctorow"."""
    words = [w for w in (search_fold(t) for t in str(text or "").split()) if w]
    if typed:
        words = [w for w in words if w not in TITLE_WORDS]
        while len(words) > 1 and _is_title(words[0]):
            words.pop(0)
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
    by_full: dict = field(default_factory=dict)         # "first last" / whole name -> slugs
    by_surname: dict = field(default_factory=dict)      # surname -> slugs
    by_first: dict = field(default_factory=dict)        # first name -> slugs
    by_part: dict = field(default_factory=dict)         # any word of a name or name_key -> slugs
    by_nickname: dict = field(default_factory=dict)     # an approved one-word nickname -> slugs
    parts: dict = field(default_factory=dict)           # slug -> every word of name and name_key
    by_title: dict = field(default_factory=dict)        # whole title words -> codes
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


def build_catalog(professors, courses, aliases=()):
    """A Catalog from catalog rows: professors (slug, name, name_key, department,
    total_reviews), courses (code, name) and approved nicknames (alias_key, slug: one
    first-name word as review_agent writes them, or a whole name)."""
    cat = Catalog()
    surnames = {}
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
        surnames[slug] = tuple(dict.fromkeys((shown[-1], key[-1])))
        for words in (shown, key):
            _add(cat.by_surname, words[-1], slug)
            if len(words) >= 2:
                _add(cat.by_first, words[0], slug)
                _add(cat.by_full, f"{words[0]} {words[-1]}", slug)
                _add(cat.by_full, " ".join(words), slug)
    # prof_aliases.ALIAS_MAP: other names RMP lists a professor under, each mapped to the
    # name_key the site keeps; skipped when that name_key isn't exactly one professor's.
    by_key = {}
    for slug, entity in cat.professors.items():
        _add(by_key, " ".join(name_words(entity.name_key, typed=False)), slug)
    static = []
    for alias, key in ALIAS_MAP.items():
        slugs = by_key.get(" ".join(name_words(key, typed=False)), ())
        if len(slugs) == 1:
            static.append({"alias_key": alias, "slug": next(iter(slugs))})
    for row in [*static, *(aliases or [])]:
        slug = row.get("slug")
        words = name_words(row.get("alias_key"), typed=False)
        if slug not in cat.professors or not words:
            continue
        if len(words) == 1:
            _another_first_name(cat, words[0], slug, surnames)
            _add(cat.by_nickname, words[0], slug)
        else:
            # First and last word too, as for a catalog name: "peter (xun) xu" is also a
            # "peter xu", so that name, which two men go by, asks which one.
            _add(cat.by_full, f"{words[0]} {words[-1]}", slug)
            _add(cat.by_full, " ".join(words), slug)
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
        query_fn("SELECT alias_key, slug FROM professor_aliases WHERE status = 'approved'", ()))
