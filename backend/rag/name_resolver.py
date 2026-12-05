"""Which catalog professors or courses a name means, by the in-memory catalog
(rag.name_catalog), and nothing else: no LLM, no database, no re-search by text later.

resolve(text) tries these in order and the first that finds anything wins:

  code        a catalog course code ("cs 3500"). Something shaped like a code the catalog
              lacks ("CS 9999") means no one.
  full        a first and last name, the whole name, a form of its name_key (which holds
              middle names), a static alias or an approved nickname ("Laney Strange")
  title       a whole course title ("Data Science" is DS2000, not every course with it)
  surname     one word, a surname ("Lee": every Lee)
  first       one word, a first name ("Stavros")
  partial     every typed word starts a different word of one name, the last one the
              surname or its first 4+ letters ("Christo Wilson")
  title_part  a run of words inside course titles, one of them not an everyday word
              ("Algorithms")
  closest     rag.name_match: the nearest spelling, "sure" only for a typo with the first
              name right

Candidates come ordered: most reviews first, then id; a title_part's by titles that start
with it, then code.
"""
from dataclasses import dataclass

from rag import entity_mentions, name_match
from rag.name_catalog import name_words, squash_code, title_words

EXACT_TIERS = frozenset({"code", "full", "title", "surname", "first", "partial", "title_part"})
# The fewest letters a surname's start may be typed with in a partial name ("Venk").
MIN_SURNAME_PREFIX = 4


@dataclass(frozen=True)
class Resolution:
    how: str                    # a tier above, or "none"
    candidates: tuple = ()      # Entity, best first
    sure: bool = False          # one candidate the name can only mean

    @property
    def kind(self):
        return self.candidates[0].kind if self.candidates else None


NONE = Resolution("none")


def _professors(catalog, slugs):
    return tuple(sorted((catalog.professors[s] for s in slugs if s in catalog.professors),
                        key=lambda e: (-(e.total_reviews or 0), e.id)))


def _courses(catalog, codes):
    return tuple(catalog.courses[c] for c in sorted(codes) if c in catalog.courses)


def _exact(how, candidates):
    return Resolution(how, candidates, len(candidates) == 1) if candidates else None


def _full(words, catalog):
    keys = [" ".join(words)]
    if len(words) > 2:
        keys.append(f"{words[0]} {words[-1]}")
    aliases = catalog.word_aliases.get(words[0]) or ()
    keys += [" ".join([a] + words[1:]) for a in sorted(aliases)]
    for key in keys:
        if key in catalog.by_full:
            return _professors(catalog, catalog.by_full[key])
    return ()


def _partial(words, catalog):
    typed_last, rest = words[-1], words[:-1]
    if len(typed_last) < MIN_SURNAME_PREFIX:
        return ()
    found = set()
    for surname, slugs in catalog.by_surname.items():
        if not surname.startswith(typed_last):
            continue
        for slug in slugs:
            parts = list(catalog.parts.get(slug, ()))
            if surname in parts:
                parts.remove(surname)
            if all(_take_prefix(parts, w) for w in rest):
                found.add(slug)
    return _professors(catalog, found)


def _take_prefix(parts, word):
    """Remove from parts the first word that starts with word; False when none does."""
    for i, p in enumerate(parts):
        if p.startswith(word):
            del parts[i]
            return True
    return False


def _title_part(text, catalog):
    words = title_words(text)
    if not words or all(w in entity_mentions._COMMON_WORDS
                        or w in entity_mentions._TITLE_EDGE_WORDS for w in words):
        return ()
    run = " ".join(words)
    hits = [(not title.startswith(run), code)
            for title, codes in catalog.by_title.items() if f" {run} " in f" {title} "
            for code in codes]
    return tuple(catalog.courses[c] for _later, c in sorted(hits))


def resolve(text, catalog):
    """The Resolution of one name (from a question or from the classifier)."""
    if not text or not str(text).strip() or catalog is None:
        return NONE
    text = str(text).strip()
    code_shape = entity_mentions._COURSE_CODE.fullmatch(text.strip(" ?!.,"))
    if code_shape:
        code = squash_code(code_shape.group(1) + code_shape.group(2))
        return _exact("code", _courses(catalog, {code})) or NONE
    words = name_words(text)
    if len(words) >= 2:
        r = _exact("full", _full(words, catalog))
        if r:
            return r
    title = " ".join(title_words(text))
    if title in catalog.by_title:
        return _exact("title", _courses(catalog, catalog.by_title[title]))
    if len(words) == 1:
        r = (_exact("surname", _professors(catalog, catalog.by_surname.get(words[0], ())))
             or _exact("first", _professors(catalog, catalog.by_first.get(words[0], ()))))
        if r:
            return r
    if len(words) >= 2:
        r = _exact("partial", _partial(words, catalog))
        if r:
            return r
    r = _exact("title_part", _title_part(text, catalog))
    if r:
        return r
    found = name_match.closest(text, catalog)
    if found and found.get("matches"):
        return Resolution("closest", tuple(found["matches"]), bool(found.get("sure")))
    return NONE
