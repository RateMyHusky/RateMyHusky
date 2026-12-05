"""Does a question name a professor or a course? A cheap check with no LLM call, made on the
words of the question against the catalog: a course code the catalog has ("CS 3500",
"ds3000"), or a word that is a professor's surname ("Guha").

Site help uses it to stay out of the way: "summarize the reviews for Guha" contains the
help keyword "review" but is a question about a professor, not about the site. The Ask
path uses it as a fallback when the classifier names no one in a question that does.

A surname that is also an everyday word ("Young", "Long", "Best") is skipped, so a site
question with one of those words still gets site help. The cost of a wrong match is small
either way: the question goes to the classifier, which sends a site question to the menu.
"""
import re

from pipeline.names import search_fold
from rag import site_help

_COURSE_CODE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,5})\s?(\d{4})(?!\d)")

# Words a question uses for its own sake. A professor surname that is one of these never
# counts as naming that professor.
_COMMON_WORDS = frozenset("""
a about above after again all also am an and any are as ask at be been before being best
both but by can class classes course courses data did do does doing down during each easy
few find for from fun get give go good great had hard has have he her here him his how i
if in into is it its just know like long love make many may me more most much my new no
not now of off old on one only or other our out over own page people prof professor
professors rate rating ratings really review reviews said same say says see she should so
some such summary take teach teaches teaching than that the their them then there these
they this those through to too under up us very want was way we well were what when where
which while who why will with would year you young your
""".split()) | frozenset(
    # Site help's own keywords stay help words even when a professor has one as a surname.
    w for e in site_help.ENTRIES for k in e.keywords for w in search_fold(k).split())
_POSSESSIVE = re.compile(r"['’]s$", re.I)


def load_names(query_fn):
    """{"surnames": {...}, "codes": {...}} from the catalog: folded professor surnames and
    squashed upper-case course codes ("CS3500")."""
    surnames = set()
    for row in query_fn("SELECT name FROM professors_catalog", ()) or []:
        toks = search_fold(row.get("name")).split()
        if toks:
            surnames.add(toks[-1])
    codes = {re.sub(r"\s+", "", (row.get("code") or "")).upper()
             for row in query_fn("SELECT code FROM course_catalog", ()) or []}
    codes.discard("")
    return {"surnames": surnames, "codes": codes}


def mentions(q, names):
    """The professors and courses q names, as hints in the order they appear: course codes
    as the catalog writes them ("CS3500"), surnames as typed ("Guha"). At most two, as the
    classifier gives."""
    if not q or not names:
        return []
    found = []          # (position, hint)
    codes = names.get("codes") or set()
    for m in _COURSE_CODE.finditer(q):
        code = (m.group(1) + m.group(2)).upper()
        if code in codes:
            found.append((m.start(), code))
    surnames = names.get("surnames") or set()
    for m in re.finditer(r"[^\W\d_][\w'’.-]*", q):
        token = _POSSESSIVE.sub("", m.group().strip("'’.-"))     # "Guha's" -> "Guha"
        word = search_fold(token)
        if len(word) >= 2 and word not in _COMMON_WORDS and word in surnames:
            found.append((m.start(), token))
    hints, seen = [], set()
    for _pos, hint in sorted(found):
        if hint.lower() not in seen:
            seen.add(hint.lower())
            hints.append(hint)
    return hints[:2]
