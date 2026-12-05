"""The closest professor or course to a name Ask couldn't find: "Stavros Tripaski" ->
Stavros Tripakis, "Christo Wilson" -> Christopher Wilson, "Discrete Structres" ->
Discrete Structures. No LLM call and no database: it reads the catalog entity_mentions
already holds (load_names).

It runs only inside retrieval, for a name the classifier or the catalog check already took
for a professor or course and that nothing matched exactly. Never over a whole question:
most everyday words are a letter or two from some surname ("class" / Cass, "chill" / Hill).

A close name can still be someone else: "Anna Kim" may be a professor with no reviews, not
Hanna Kim. So a professor match is "sure" (answered about) only when the first name is the
catalog's or the start of it and the surname is at most a typo away; anything looser is
offered as a "did you mean" for the user to pick.
"""
from difflib import SequenceMatcher

from pipeline.names import search_fold

from rag import entity_mentions

# A name counts as found only this close (0-1, difflib's ratio, weighted as below), and
# a second candidate this close to the best makes it a question of which one.
MIN_SCORE = 0.85
TIE_MARGIN = 0.03
MAX_SUGGESTIONS = 5
# A lone word shorter than this is too easy to land near some surname ("algo", "Lee"). A
# lone word is matched only when typed with a capital, as a name is: lower-case "hardest"
# and "person" sit a letter from Hardesty and Persons.
MIN_SINGLE_WORD = 5
# A typed first name this far from the catalog's isn't the same name ("Dan" / Diane).
MIN_FIRST = 0.8
# A professor is answered about outright only with the first name right (or its start) and
# a surname at least this close ("Tripaski" / Tripakis, not "Verma" / Varma).
SURE_LAST = 0.85
_TITLE_WORDS = ("professor", "prof", "dr", "doctor", "instructor", "teacher")


def _ratio(a, b):
    m = SequenceMatcher(None, a, b)
    if m.real_quick_ratio() < 0.75 or m.quick_ratio() < 0.75:
        return 0.0
    return m.ratio()


def _name_words(hint):
    """Folded words of a professor hint without titles, misspelled ones too ("proffesor")."""
    words = search_fold(hint).split()
    return [w for w in words
            if not any(w == t or (len(w) > 4 and _ratio(w, t) >= 0.8) for t in _TITLE_WORDS)]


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


def _candidates(names, initial):
    """The catalog professors whose surname starts with initial: a surname is only matched
    on its first letter (_last_score), so the rest needn't be scored."""
    index = names.get("professors_by_initial")
    if index is not None:
        return index.get(initial) or []
    return [p for p in names.get("professors") or []
            if (p["folded"].split() or [""])[-1][:1] == initial]


def _professors(hint, names):
    """[(score, sure, professor)] for the professors close enough to hint."""
    words = _name_words(hint)
    if not words or len(words) > 4:
        return []
    if all(w in entity_mentions._COMMON_WORDS for w in words):
        return []       # "the class", "that prof": no name to be near
    if len(words) == 1:
        if words[0] in entity_mentions._COMMON_WORDS:
            return []   # "class" is a letter from Cass
        if words[0] in (names.get("first_names") or ()):
            return []   # a first name ("Peter"): name search finds those, not a near surname
        typed = [w for w in str(hint).split() if search_fold(w) == words[0]]
        capitalised = bool(typed) and typed[-1][:1].isupper()
    scored = []
    for p in _candidates(names, words[-1][:1]):
        toks = p["folded"].split()
        if not toks:
            continue
        first, last = toks[0], toks[-1]
        if len(words) == 1:
            if words[0] == last:
                score, sure = 1.0, True     # "Proffesor Gold": only the title was misspelled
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


def _courses(hint, names):
    title = entity_mentions._fold_words(hint)
    if len(title.split()) < 2:
        return []
    hints = names.get("title_hints") or {}
    courses = names.get("courses") or {}
    scored = []
    for t in names.get("titles") or ():
        score = _ratio(title, t)
        if score >= MIN_SCORE:
            for code, name in courses.get(t) or [(hints.get(t), t)]:
                scored.append((score, True, {"code": code, "name": name}))
    return scored


def closest(hint, names):
    """{"kind": "professor" | "course", "matches": [...], "score", "sure"} for the professors
    (dicts with slug, name, department, name_key, total_reviews) or courses (code, name)
    closest to hint, best first; several when they are about as close. "sure": one match the
    hint can only mean (see the module docstring), safe to answer about without asking. None
    when nothing is close enough."""
    if not hint or not names:
        return None
    best = None
    for kind, scored in (("professor", _professors(hint, names)),
                         ("course", _courses(hint, names))):
        if not scored:
            continue
        scored.sort(key=lambda s: -s[0])
        top = scored[0][0]
        near = [(sure, m) for s, sure, m in scored if top - s <= TIE_MARGIN][:MAX_SUGGESTIONS]
        if best is None or top > best["score"]:
            best = {"kind": kind, "matches": [m for _sure, m in near], "score": round(top, 3),
                    "sure": len(near) == 1 and near[0][0]}
    if best and best["kind"] == "professor":
        best["matches"] = [{"slug": m["slug"], "name": m["name"],
                            "department": m.get("department") or "",
                            "name_key": m.get("name_key"), "total_reviews": m.get("total_reviews")}
                           for m in best["matches"]]
    return best
