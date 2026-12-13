"""The closest professor or course to a name Ask couldn't find: "Stavros Tripaski" ->
Stavros Tripakis, "Christo Wilson" -> Christopher Wilson, "Discrete Structres" ->
Discrete Structures. No LLM call and no database: it reads the in-memory catalog
(rag.name_catalog), and rag.name_resolver calls it last, for a name no exact tier found.

It runs only inside retrieval, for a name the classifier or the catalog check already took
for a professor or course and that nothing matched exactly. Never over a whole question:
most everyday words are a letter or two from some surname ("class" / Cass, "chill" / Hill).

A close name can still be someone else: "Anna Kim" may be a professor with no reviews, not
Hanna Kim. So a professor match is "sure" (answered about) only when the first name is the
catalog's or the start of it and the surname is at most a typo away; anything looser is
offered as a "did you mean" for the user to pick.
"""
from difflib import SequenceMatcher

from rag import entity_mentions
from rag.name_catalog import name_words, title_words

# A name counts as found only this close (0-1, difflib's ratio, weighted as below), and
# a second candidate this close to the best makes it a question of which one.
MIN_SCORE = 0.85
TIE_MARGIN = 0.03
MAX_SUGGESTIONS = 5
# A lone word shorter than this is too easy to land near some surname ("algo", "Lee"). A
# lone word is matched only when typed with a capital, as a name is, or when the classifier
# listed it as a professor: lower-case "hardest" and "person" sit a letter from Hardesty and
# Persons, but students type surnames in lower case too ("is lieberher good").
MIN_SINGLE_WORD = 5
# A typed first name this far from the catalog's isn't the same name ("Dan" / Diane).
MIN_FIRST = 0.8
# A professor is answered about outright only with the first name right (or its start) and
# a surname at least this close ("Tripaski" / Tripakis, not "Verma" / Varma).
SURE_LAST = 0.85


def _ratio(a, b):
    m = SequenceMatcher(None, a, b)
    if m.real_quick_ratio() < 0.75 or m.quick_ratio() < 0.75:
        return 0.0
    return m.ratio()


def _first_score(typed, first):
    if typed == first or (len(typed) >= 3 and first.startswith(typed)):
        return 1.0      # "Greg" for Gregory, "Raj" for Rajagopal
    return _ratio(typed, first)


def _last_score(typed, last, first_exact):
    if typed == last:
        return 1.0
    if last.startswith(typed) and (len(typed) >= 4 or first_exact):
        return 0.95     # "Venkat" for Venkatesaramani; "Leena R" for Leena Razzaq
    if typed[:1] != last[:1]:
        return 0.0      # a typo seldom hits the first letter; "chill" is not Hill
    return _ratio(typed, last)


def _candidates(catalog, initial):
    """(professor, its shown name's words) for every professor whose surname starts with
    initial: a surname is only matched on its first letter (_last_score)."""
    seen = set()
    for surname, slugs in catalog.by_surname.items():
        if surname[:1] != initial:
            continue
        for slug in sorted(slugs):
            if slug not in seen:
                seen.add(slug)
                p = catalog.professors[slug]
                yield p, name_words(p.name, typed=False)


def _professors(hint, catalog, listed=False):
    """[(score, sure, Entity)] for the professors close enough to hint. listed: the
    classifier listed hint as a professor, so a lone word needn't be capitalised."""
    words = name_words(hint)
    if not words or len(words) > 4:
        return []
    if all(w in entity_mentions._COMMON_WORDS for w in words):
        return []       # "the class", "that prof": no name to be near
    if len(words) == 1:
        if words[0] in catalog.by_first:
            return []   # a first name ("Peter"): the exact tiers find those, not a near surname
        typed = [w for w in str(hint).split() if name_words(w) == words]
        capitalised = listed or (bool(typed) and typed[-1][:1].isupper())
    scored = []
    for p, toks in _candidates(catalog, words[-1][:1]):
        if not toks:
            continue
        first, last = toks[0], toks[-1]
        if len(words) == 1:
            if words[0] == last:
                score, sure = 1.0, True
            elif len(words[0]) < MIN_SINGLE_WORD or not capitalised or words[0][:1] != last[:1]:
                continue
            else:
                # no prefixes: "Peter" is not Peterka. A near surname alone may be someone
                # else's ("Peterson" / Petersen), so it is only ever a suggestion.
                score, sure = _ratio(words[0], last), False
        else:
            fs = _first_score(words[0], first)
            if fs < MIN_FIRST:
                continue
            ls = _last_score(words[-1], last, fs == 1.0)
            if ls < 0.8:
                continue
            score, sure = 0.6 * ls + 0.4 * fs, fs == 1.0 and ls >= SURE_LAST
        if score >= MIN_SCORE:
            scored.append((score, sure, p))
    return scored


def _courses(hint, catalog):
    title = " ".join(title_words(hint))
    if len(title.split()) < 2:
        return []
    scored = []
    for t, codes in catalog.by_title.items():
        # As with surnames, a typo seldom hits the first letter; and lengths this far apart
        # can't reach MIN_SCORE. Both checks skip difflib for nearly every title.
        if t[:1] != title[:1] or 2 * min(len(t), len(title)) < MIN_SCORE * (len(t) + len(title)):
            continue
        score = _ratio(title, t)
        if score >= MIN_SCORE:
            scored.extend((score, True, catalog.courses[c]) for c in sorted(codes))
    return scored


def closest(hint, catalog, kinds=None, listed=False):
    """{"kind": "professor" | "course", "matches": [Entity, ...], "score", "sure"} for the
    professors or courses closest to hint, best first; several when they are about as close.
    "sure": one match the hint can only mean (see the module docstring), safe to answer
    about without asking. None when nothing is close enough. kinds: only these kinds
    ("professor", "course"); None for both. listed: the classifier listed hint as a
    professor (_professors)."""
    if not hint or catalog is None:
        return None
    best = None
    for kind, find in (("professor", _professors), ("course", _courses)):
        scored = (find(hint, catalog, listed) if kind == "professor" else find(hint, catalog)) \
            if kinds is None or kind in kinds else []
        if not scored:
            continue
        scored.sort(key=lambda s: (-s[0], s[2].id))
        top = scored[0][0]
        near = [(sure, m) for s, sure, m in scored if top - s <= TIE_MARGIN][:MAX_SUGGESTIONS]
        if best is None or top > best["score"]:
            best = {"kind": kind, "matches": [m for _sure, m in near], "score": round(top, 3),
                    "sure": len(near) == 1 and near[0][0]}
    return best
