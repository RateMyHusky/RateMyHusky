"""Which catalog professors or courses a name means, by the in-memory catalog
(rag.name_catalog), and nothing else: no LLM, no database, no re-search by text later.

resolve(text) tries these in order and the first that finds anything wins:

  code        a catalog course code ("cs 3500"). Something shaped like a code the catalog
              lacks ("CS 9999") means no one.
  full        a first and last name, the whole name, a form of its name_key (which holds
              middle names), an approved nickname, or a prof_aliases.ALIAS_MAP name
              ("Laney Strange")
  title       a whole course title ("Data Science" is DS2000, not every course with it)
  nickname    a course nickname (name_catalog.COURSE_NICKNAMES: "fundies 2" is CS2510)
  surname     one word, a surname ("Lee": every Lee)
  part        one word, any other word of a name or name_key: a first or middle name
              ("Stavros", "Amir"), as the site's name search finds them
  partial     every typed word starts a different word of one name, the last one the
              surname or its first 4+ letters ("Christo Wilson")
  title_part  a run of words inside course titles, one of them not an everyday word
              ("Algorithms")
  closest     rag.name_match: the nearest spelling, "sure" only for a typo with the first
              name right; a lone lower-case surname only when the classifier listed it
              as a professor

Candidates come ordered: most reviews first, then id; a title_part's by titles that start
with it, then code.
"""
from dataclasses import dataclass
import re

from rag import entity_mentions, name_match
from rag.chat_gate import MAX_QUERY_LEN
from rag.name_catalog import COURSE_NICKNAMES, is_title, name_words, squash_code, title_words

EXACT_TIERS = frozenset({"code", "full", "title", "nickname", "surname", "part", "partial",
                         "title_part"})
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


KINDS = ("professor", "course")


def resolve(text, catalog, kind=None, listed=False):
    """The Resolution of one name (from a question or from the classifier). kind
    ("professor" or "course") looks the name up in that index alone, as the classifier's tool
    says it is one: a course-shaped name is then never a professor, and a professor's name
    never a course title. None tries both, professors' tiers first where they compete.
    listed: the classifier listed it as a professor, so a lone word typed in lower case may
    still be a misspelled surname (rag.name_match)."""
    if not text or not str(text).strip() or catalog is None:
        return NONE
    people = kind in (None, "professor")
    courses = kind in (None, "course")
    text = str(text).strip()
    code_shape = entity_mentions._COURSE_CODE.fullmatch(text.strip(" ?!.,"))
    if code_shape:
        if not courses:
            return NONE
        code = squash_code(code_shape.group(1) + code_shape.group(2))
        return _exact("code", _courses(catalog, {code})) or NONE
    words = name_words(text)
    if people and len(words) >= 2:
        r = _exact("full", _full(words, catalog))
        if r:
            return r
    title = " ".join(title_words(text))
    if courses and title in COURSE_NICKNAMES:
        r = _exact("nickname", _courses(catalog, set(COURSE_NICKNAMES[title])))
        if r:
            return r
    if courses and title in catalog.by_title:
        return _exact("title", _courses(catalog, catalog.by_title[title]))
    if people and len(words) == 1:
        # An approved nickname counts as much as a surname: "Jay" may be either.
        r = (_exact("surname", _professors(catalog, catalog.by_surname.get(words[0], set())
                                           | catalog.by_nickname.get(words[0], set())))
             or _exact("part", _professors(catalog, catalog.by_part.get(words[0], ()))))
        if r:
            return r
    if people and len(words) >= 2:
        r = _exact("partial", _partial(words, catalog))
        if r:
            return r
    if courses:
        r = _exact("title_part", _title_part(text, catalog))
        if r:
            return r
    found = name_match.closest(text, catalog, kinds=None if kind is None else (kind,),
                               listed=listed)
    if found and found.get("matches"):
        return Resolution("closest", tuple(found["matches"]), bool(found.get("sure")))
    return NONE


# ── what a question names ──

@dataclass
class Mention:
    """One name in a question: as typed, or as the classifier gave it."""
    text: str
    start: int | None           # where the question says it; None when it doesn't spell it out
    end: int | None
    source: str                 # "question" | "classifier" | "fallback"
    resolution: Resolution
    # The question names it exactly (a code, full name or whole title); kept when a classifier
    # name that narrows it takes its place (_merge).
    exact: bool = False

    @property
    def ids(self):
        return {e.id for e in self.resolution.candidates}


@dataclass(frozen=True)
class Decision:
    kind: str                       # "answer" | "ask" | "none"
    entity: object = None           # the Entity answered about
    candidates: tuple = ()          # the Entities to choose from
    corrected_from: str | None = None   # what was typed, when it isn't the entity's name
    suggested: bool = False         # ask: nothing matched exactly, these are the closest
    bare: bool = False              # ask: a surname or first name alone


_WORD = re.compile(r"[^\W\d_][\w'’.-]*")
_FULL_NAME_MAX_WORDS = 4


def _tokens(q):
    """[(start, end, folded word)] for the question's words, a possessive "'s" dropped."""
    out = []
    for m in _WORD.finditer(q):
        token = entity_mentions._POSSESSIVE.sub("", m.group().strip("'’.-"))
        words = name_words(token, typed=False)
        if words:
            out.append((m.start(), m.start() + len(token), words[0]))
    return out


def _question_names(q, catalog, kinds=KINDS):
    """What the question certainly names, by its own words: catalog course codes, full names
    with no everyday word in them or typed with capitals ("Will Smith", not "will smith
    teach"), and whole course titles. kinds: only professors, only courses, or both."""
    found = []
    courses = "course" in kinds
    for m in entity_mentions._COURSE_CODE.finditer(q) if courses else ():
        r = resolve(m.group(), catalog, "course")
        if r.candidates:
            found.append(Mention(m.group(), m.start(), m.end(), "question", r, exact=True))
    toks = _tokens(q) if "professor" in kinds else []
    for i in range(len(toks)):
        for j in range(i + 2, min(len(toks), i + _FULL_NAME_MAX_WORDS) + 1):
            run = toks[i:j]
            if any(q[a[1]:b[0]].strip() for a, b in zip(run, run[1:])):
                break       # only spaces may separate a name's words
            words = [t[2] for t in run]
            if any(w in entity_mentions._COMMON_WORDS for w in words) and                     not all(q[t[0]].isupper() for t in run):
                continue
            text = q[run[0][0]:run[-1][1]]
            if " ".join(name_words(text, typed=False)) in catalog.by_full:
                found.append(Mention(text, run[0][0], run[-1][1], "question",
                                     resolve(text, catalog, "professor"), exact=True))
    names = catalog.site_help_names()
    spaced = [t for t in re.finditer(r"\S+", entity_mentions._DASHES.sub(" ", q))
              if title_words(t.group())]
    for i, j, whole in (entity_mentions._title_spans([" ".join(title_words(t.group()))
                                                      for t in spaced], names)
                        if courses else ()):
        if whole:
            a, b = spaced[i].start(), spaced[j - 1].end()
            text = q[a:b].rstrip("?!.,;:'\"’")
            found.append(Mention(text, a, a + len(text), "question",
                                 resolve(text, catalog, "course"), exact=True))
    # A name inside a longer one the question also names ("Data Science" in "Foundations
    # of Data Science", "Charles Cox" in "Charles Cox III") is that one.
    found.sort(key=lambda m: (m.start, -(m.end - m.start)))
    kept = []
    for m in found:
        if not any(k.start <= m.start and m.end <= k.end for k in kept):
            kept.append(m)
    return kept


def _locate(text, q, resolution, toks):
    """(start, end) of where q says a classifier name: its words as a run of the question's
    words, else one of its words that is a word of a candidate's name ("guha" for "Olin
    Guha"), else the code however spaced. (None, None) when q doesn't spell it out."""
    words = name_words(text) or title_words(text)
    folded = [t[2] for t in toks]
    for i in range(len(toks) - len(words) + 1):
        if words and folded[i:i + len(words)] == words:
            return toks[i][0], toks[i + len(words) - 1][1]
    names = {w for e in resolution.candidates if e.kind == "professor"
             for w in name_words(e.name, typed=False) + name_words(e.name_key, typed=False)}
    for start, end, word in toks:
        if word in words and word in names:
            return start, end
    codes = {e.id for e in resolution.candidates if e.kind == "course"}
    for m in entity_mentions._COURSE_CODE.finditer(q):
        if squash_code(m.group(1) + m.group(2)) in codes:
            return m.start(), m.end()
    return None, None


def _same(a, b):
    if a.start is not None and b.start is not None and a.start < b.end and b.start < a.end:
        return True
    return bool(a.ids) and bool(b.ids) and (a.ids <= b.ids or b.ids <= a.ids)


def _replaces(m, same):
    """m takes the place of same, a mention of the same name: it has fewer candidates, but a
    name that finds no one never replaces one that does, and the classifier's reading never
    replaces an exact name in the question unless it narrows it (its candidates are some of
    the question's): "Discrete Structures" listed as a professor can't hide the course."""
    if not m.ids:
        return False
    if not same.ids:
        return True
    if same.source == "question" and m.source != "question" and not m.ids <= same.ids:
        return False
    return len(m.ids) < len(same.ids)


def _merge(mentions):
    """One mention per name: the one with fewer candidates (on a tie, the first: the
    question's own before the classifier's), placed where either was first said (_replaces
    says when a later one wins)."""
    out = []
    for m in mentions:
        same = next((o for o in out if _same(o, m)), None)
        if same is None:
            out.append(m)
            continue
        keep = m if _replaces(m, same) else same
        # Narrowing an exact name keeps it exact: its candidates are some of the exact ones.
        keep.exact = keep.exact or any(x.exact and keep.ids <= x.ids for x in (same, m))
        starts = [(x.start, x.end) for x in (same, m) if x.start is not None]
        if starts:
            keep.start, keep.end = min(starts)
        out[out.index(same)] = keep
    return out


def _fallback(name, q, toks, catalog):
    """The Mention for a surname the question reads as a name (entity_mentions strict),
    taken with the name words next to it ("raj venkat", not "raj"): the run of words around
    it that only spaces separate and that aren't everyday words unless capitalised as a name
    ("Richard West"), at most _FULL_NAME_MAX_WORDS. A run longer than the surname that is no one's name ("White
    Hall") is no one."""
    start, end = _locate(name, q, resolve(name, catalog, "professor"), toks)
    at = next((i for i, t in enumerate(toks) if t[0] == start), None)
    if at is None:
        return None

    def joins(a, b, new):
        """Token new (a or b) joins the run: only spaces between a and b, never a title
        ("Professor"), and not an everyday word unless typed with a capital past the
        question's first word (which is capitalised anyway)."""
        word = toks[new][2]
        if q[toks[a][1]:toks[b][0]].strip() or not name_words(word) or is_title(word):
            return False
        return word not in entity_mentions._COMMON_WORDS or (
            new > 0 and q[toks[new][0]].isupper())
    lo = hi = at
    while lo > 0 and hi - lo + 1 < _FULL_NAME_MAX_WORDS and joins(lo - 1, lo, lo - 1):
        lo -= 1
    while hi + 1 < len(toks) and hi - lo + 1 < _FULL_NAME_MAX_WORDS and joins(hi, hi + 1, hi + 1):
        hi += 1
    text = q[toks[lo][0]:toks[hi][1]]
    r = resolve(text, catalog, "professor")
    if lo != hi and not r.candidates:
        return None
    return Mention(text, toks[lo][0], toks[hi][1], "fallback", r)


def find_mentions(q, classifier_names, catalog, limit=2, kinds=None):
    """The professors and courses q names, as Mentions in the order q names them (one it
    doesn't spell out last), at most limit. From q's own words only what is certain (codes,
    full names without everyday words, whole titles); the classifier's names resolved the same
    way; and only when neither names anyone, a surname that reads as one (capitalised mid-
    question or possessive: entity_mentions.mentions strict).

    A classifier name is a string (either kind) or a (name, kind) pair, which looks it up only
    as that kind (resolve). What q's own words certainly name (codes, full names, whole
    titles) is always read as both kinds, whatever the classifier says: an exact match in the
    catalog beats its reading. kinds limits only the loose reading of q's words: the surname
    fallback runs only when "professor" is in kinds (None: both kinds)."""
    if not q or catalog is None or len(q) > MAX_QUERY_LEN:
        return []
    kinds = KINDS if kinds is None else tuple(kinds)
    toks = _tokens(q)
    mentions = _question_names(q, catalog)
    seen = set()
    for item in classifier_names or []:
        name, kind = item if isinstance(item, tuple) else (item, None)
        name = str(name or "").strip()
        if not name or (name.lower(), kind) in seen:
            continue
        seen.add((name.lower(), kind))
        r = resolve(name, catalog, kind, listed=kind == "professor")
        start, end = _locate(name, q, r, toks)
        mentions.append(Mention(name, start, end, "classifier", r))
    if "professor" in kinds and not any(m.ids for m in mentions):
        for name in entity_mentions.mentions(q, catalog.site_help_names(), strict=True):
            mention = _fallback(name, q, toks, catalog)
            if mention:
                mentions.append(mention)
    mentions = _merge(mentions)
    if any(m.ids for m in mentions):
        mentions = [m for m in mentions if m.ids]   # junk ("CS course") gives way to a name
    mentions.sort(key=lambda m: (m.start is None, m.start or 0))
    kept = mentions[:limit]
    # An exact professor name is never cut for the limit: it takes the last place, so a
    # question about courses and a named professor is about that professor.
    if kept and not any(_exact_professor(m) for m in kept):
        late = next((m for m in mentions[limit:] if _exact_professor(m)), None)
        if late:
            kept = kept[:-1] + [late]
    return kept


def _exact_professor(m):
    return m.exact and bool(m.ids) and m.resolution.kind == "professor"


def names_a_professor_exactly(mentions):
    """Whether one of mentions is a professor the question names exactly (a full name), not a
    guess from a surname or the classifier."""
    return any(_exact_professor(m) for m in mentions)


# ── what to do about one ──

def _typed_is_the_name(text, entity):
    """The typed words are all words of the entity's name (or code): "prof guha" for Olin
    Guha, "Algorithms" for Algorithms and Data. Not a nickname, a misspelling or a start."""
    if entity.kind == "course":
        words = title_words(text)
        return squash_code(text) == entity.id or (bool(words) and set(words) <= set(
            title_words(entity.name)))
    words = name_words(text)
    return bool(words) and set(words) <= set(name_words(entity.name, typed=False)
                                             + name_words(entity.name_key, typed=False))


def decide(mention, picked_slugs=()):
    """What Ask does about one mention: answer about one entity, ask which of several, or
    nothing (no one has that name)."""
    r = mention.resolution
    if not r.candidates:
        return Decision("none")
    picked = next((e for e in r.candidates
                   if e.kind == "professor" and e.id in set(picked_slugs or ())), None)
    if picked:
        return Decision("answer", picked)
    if len(r.candidates) == 1 and (r.how in EXACT_TIERS or (r.how == "closest" and r.sure)):
        e = r.candidates[0]
        return Decision("answer", e, corrected_from=(
            None if _typed_is_the_name(mention.text, e) else mention.text))
    return Decision("ask", candidates=r.candidates, suggested=r.how == "closest",
                    bare=r.how in ("surname", "part"))
