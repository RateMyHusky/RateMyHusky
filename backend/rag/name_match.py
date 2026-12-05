"""The closest professor or course to a name Ask couldn't find: "Stavros Tripaski" ->
Stavros Tripakis, "Christo Wilson" -> Christopher Wilson, "Discrete Structres" ->
Discrete Structures. No LLM call and no database: it reads the catalog entity_mentions
already holds (load_names).

It runs only inside retrieval, for a name the classifier or the catalog check already took
for a professor or course and that nothing matched exactly. Never over a whole question:
most everyday words are a letter or two from some surname ("class" / Cass, "chill" / Hill).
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


def _professors(hint, names):
    words = _name_words(hint)
    if not words or len(words) > 4:
        return []
    if len(words) == 1:
        if words[0] in entity_mentions._COMMON_WORDS:
            return []   # "class" is a letter from Cass
        if any(p["folded"].split()[:1] == words for p in names.get("professors") or []):
            return []   # a first name ("Peter"): name search finds those, not a near surname
        typed = [w for w in str(hint).split() if search_fold(w) == words[0]]
        capitalised = bool(typed) and typed[-1][:1].isupper()
    scored = []
    for p in names.get("professors") or []:
        toks = p["folded"].split()
        if not toks:
            continue
        first, last = toks[0], toks[-1]
        if len(words) == 1:
            if words[0] == last:
                score = 1.0     # "Proffesor Gold": only the title was misspelled
            elif len(words[0]) < MIN_SINGLE_WORD or not capitalised or words[0][:1] != last[:1]:
                continue
            else:
                score = _ratio(words[0], last)      # no prefixes: "Peter" is not Peterka
        else:
            fs = _first_score(words[0], first)
            if fs < 0.75:
                continue
            ls = _last_score(words[-1], last, fs == 1.0)
            if ls < 0.8:
                continue
            score = 0.6 * ls + 0.4 * fs
        if score >= MIN_SCORE:
            scored.append((score, p))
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
                scored.append((score, {"code": code, "name": name}))
    return scored


def closest(hint, names):
    """{"kind": "professor" | "course", "matches": [...], "score"} for the professors (dicts
    with slug, name, department) or courses (code, name) closest to hint, best first; one
    match when it stands out, several when they are about as close. None when nothing is
    close enough."""
    if not hint or not names:
        return None
    best = None
    for kind, scored in (("professor", _professors(hint, names)),
                         ("course", _courses(hint, names))):
        if not scored:
            continue
        scored.sort(key=lambda s: -s[0])
        top = scored[0][0]
        near = [m for s, m in scored if top - s <= TIE_MARGIN][:MAX_SUGGESTIONS]
        if best is None or top > best["score"]:
            best = {"kind": kind, "matches": near, "score": round(top, 3)}
    if best and best["kind"] == "professor":
        best["matches"] = [{"slug": m["slug"], "name": m["name"],
                            "department": m.get("department") or ""} for m in best["matches"]]
    return best
