"""Does a question name a professor or a course? A cheap check with no LLM call, made on the
words of the question against the catalog: a course code the catalog has ("CS 3500",
"ds3000"), a course title or a distinctive part of one ("Foundations of Data Science",
"data science"), or a word that is a professor's surname ("Guha").

Site help uses it to stay out of the way: "summarize the reviews for Guha" contains the
help keyword "review" but is a question about a professor, not about the site, and "is
Foundations of Data Science hard?" contains the help keyword "data" but is about a course.
The Ask path uses it as a fallback when the classifier names no one in a question that
does; there only codes and surnames count, and a surname only where it reads as a name
(strict=True), since a wrong match there answers about the wrong professor.

A surname that is also an everyday word ("Young", "Long", "Best", "Spring") is skipped, so a
site question with one of those words still gets site help.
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
spring summer fall winter autumn january february march april june july august september
october november december monday tuesday wednesday thursday friday saturday sunday
semester semesters term terms session sessions section sections lab labs lecture lectures
exam exams midterm midterms final finals quiz quizzes homework project projects grade
grades grading curve curved credit credits major minor elective electives online hybrid
campus coop honors prerequisite prereq syllabus textbook attendance workload office hours
schedule waitlist registration seat seats first second third freshman sophomore junior
senior graduate undergrad worth fair strict tough bad worst nice kind free early late
morning evening night north east west south
""".split()) | frozenset(
    # Site help's own keywords stay help words even when a professor has one as a surname.
    w for e in site_help.ENTRIES for k in e.keywords for w in search_fold(k).split())
_POSSESSIVE = re.compile(r"['’]s$", re.I)
# A word right before a surname that makes it a name even when typed in lower case.
_TITLES = frozenset({"prof", "professor", "dr", "mr", "mrs", "ms", "mx", "instructor"})

# Words that can't start or end a distinctive part of a course title: "of Data" or
# "Introduction to" names no course. A whole title is kept even when it starts with one.
_TITLE_EDGE_WORDS = frozenset("""
of to and the in for a an with on at by from into or vs i ii iii iv v 1 2 3 4 5
intro introduction topics special seminar advanced fundamentals principles foundations
studies study independent directed research practicum recitation honors reading readings
""".split())
# Longest title part a question is checked for, in words.
_TITLE_MAX_WORDS = 8


def _fold_words(text):
    """search_fold with hyphens and slashes as word breaks ("Object-Oriented" -> two words)."""
    return search_fold(re.sub(r"[-/–—]", " ", text or ""))


def _title_phrases(title):
    """The phrases of a course title a question may use for it: the whole title, and every
    run of two or more of its words that neither starts nor ends with a filler word. A phrase
    made only of everyday words ("course review") names nothing."""
    words = _fold_words(title).split()[:_TITLE_MAX_WORDS]
    out = set()
    if len(words) < 2:
        return out
    for i in range(len(words)):
        for j in range(i + 2, len(words) + 1):
            part = words[i:j]
            whole = i == 0 and j == len(words)
            if not whole and (part[0] in _TITLE_EDGE_WORDS or part[-1] in _TITLE_EDGE_WORDS):
                continue
            if all(w in _COMMON_WORDS or w in _TITLE_EDGE_WORDS for w in part):
                continue
            out.add(" ".join(part))
    return out


def load_names(query_fn):
    """{"surnames", "codes", "titles"} from the catalog: folded professor surnames, squashed
    upper-case course codes ("CS3500"), and folded course-title phrases (_title_phrases)."""
    surnames = set()
    for row in query_fn("SELECT name FROM professors_catalog", ()) or []:
        toks = search_fold(row.get("name")).split()
        if toks:
            surnames.add(toks[-1])
    codes, titles = set(), set()
    for row in query_fn("SELECT code, name FROM course_catalog", ()) or []:
        codes.add(re.sub(r"\s+", "", (row.get("code") or "")).upper())
        titles |= _title_phrases(row.get("name"))
    codes.discard("")
    return {"surnames": surnames, "codes": codes, "titles": titles}


def names_course_title(q, names):
    """True when q contains a catalog course title, or a distinctive part of one."""
    titles = (names or {}).get("titles")
    if not q or not titles:
        return False
    words = _fold_words(q).split()
    for i in range(len(words)):
        for j in range(i + 2, min(len(words), i + _TITLE_MAX_WORDS) + 1):
            if " ".join(words[i:j]) in titles:
                return True
    return False


def names_someone(q, names):
    """For site help: does q name a professor or course in any way mentions or
    names_course_title recognises?"""
    return bool(mentions(q, names)) or names_course_title(q, names)


def _reads_as_name(q, m, token):
    """strict mode: a surname counts only where it reads as a name: capitalised as typed
    (not as the question's first word, which is capitalised anyway), possessive ("guha's"),
    or right after a title ("prof guha")."""
    if _POSSESSIVE.search(m.group().rstrip(".")):
        return True
    before = re.findall(r"[\w]+", q[:m.start()])
    if before and search_fold(before[-1]) in _TITLES:
        return True
    return bool(before) and token[:1].isupper()


def mentions(q, names, strict=False):
    """The professors and courses q names, as hints in the order they appear: course codes
    as the catalog writes them ("CS3500"), surnames as typed ("Guha"). At most two, as the
    classifier gives. strict: a surname counts only where it reads as a name (_reads_as_name)."""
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
            if strict and not _reads_as_name(q, m, token):
                continue
            found.append((m.start(), token))
    hints, seen = [], set()
    for _pos, hint in sorted(found):
        if hint.lower() not in seen:
            seen.add(hint.lower())
            hints.append(hint)
    return hints[:2]
