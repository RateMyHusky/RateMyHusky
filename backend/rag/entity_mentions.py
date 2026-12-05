"""Does a question name a professor or a course? A cheap check with no LLM call, made on the
words of the question against the catalog: a course code the catalog has ("CS 3500",
"ds3000"), a course title ("Foundations of Data Science"), or a word that is a professor's
surname ("Guha").

Site help uses it to stay out of the way (site_help_hits): "summarize the reviews for Guha"
contains the help keyword "review" but is a question about a professor, not about the site.
A help keyword inside a course title or a distinctive part of one ("data" in "is data
science hard?") doesn't count either, but a part alone ("computer science", "co op") is too
common to say the question is about a course, so the question's other help words still do.
The Ask path uses mentions as a fallback when the classifier names no one in a question
that does; there only codes and surnames count, and a surname only where it reads as a name
(strict=True), since a wrong match there answers about the wrong professor.

A surname that is also an everyday word ("Young", "Long", "Spring", "West") counts only right
after a title ("Prof West") or as a capitalised possessive ("West's"), so a site question
with one of those words still gets site help.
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
# Longest title part a question is checked for, in words (a whole title may be longer).
_TITLE_MAX_WORDS = 8
_DASHES = re.compile(r"[-/–—]")


def _fold_words(text):
    """search_fold with hyphens and slashes as word breaks ("Object-Oriented" -> two words)."""
    return search_fold(_DASHES.sub(" ", text or ""))


def _title_phrases(title):
    """(whole, parts) for a course title, folded. whole: the title itself, if it has two or
    more words and not only everyday or filler ones ("Course Review"), else None. parts: every
    run of 2 to _TITLE_MAX_WORDS of its words, other than the whole, that neither starts nor
    ends with a filler word and isn't only everyday words."""
    words = _fold_words(title).split()
    if len(words) < 2:
        return None, set()

    def plain(part):
        return all(w in _COMMON_WORDS or w in _TITLE_EDGE_WORDS for w in part)

    whole = None if plain(words) else " ".join(words)
    parts = set()
    for i in range(len(words)):
        for j in range(i + 2, min(len(words), i + _TITLE_MAX_WORDS) + 1):
            part = words[i:j]
            if (i == 0 and j == len(words)) or part[0] in _TITLE_EDGE_WORDS \
                    or part[-1] in _TITLE_EDGE_WORDS or plain(part):
                continue
            parts.add(" ".join(part))
    return whole, parts


def load_names(query_fn):
    """{"surnames", "codes", "titles", "title_parts"} from the catalog: folded professor
    surnames, squashed upper-case course codes ("CS3500"), and folded whole course titles and
    distinctive parts of them (_title_phrases)."""
    surnames = set()
    for row in query_fn("SELECT name FROM professors_catalog", ()) or []:
        toks = search_fold(row.get("name")).split()
        if toks:
            surnames.add(toks[-1])
    codes, titles, parts = set(), set(), set()
    for row in query_fn("SELECT code, name FROM course_catalog", ()) or []:
        codes.add(re.sub(r"\s+", "", (row.get("code") or "")).upper())
        whole, title_parts = _title_phrases(row.get("name"))
        if whole:
            titles.add(whole)
        parts |= title_parts
    codes.discard("")
    parts -= titles        # a phrase that is some course's whole title names that course
    return {"surnames": surnames, "codes": codes, "titles": titles, "title_parts": parts}


def _title_spans(words, names):
    """(start, end, whole) spans of the folded question words that are a catalog course
    title (whole=True) or a distinctive part of one."""
    titles = names.get("titles") or set()
    parts = names.get("title_parts") or set()
    if not titles and not parts:
        return []
    spans = []
    for i in range(len(words)):
        for j in range(i + 2, len(words) + 1):
            phrase = " ".join(words[i:j])
            if phrase in titles:
                spans.append((i, j, True))
            elif j - i <= _TITLE_MAX_WORDS and phrase in parts:
                spans.append((i, j, False))
    return spans


def site_help_hits(q, names):
    """site_help.matches for q, minus what is really a question about a professor or course.
    A help keyword inside a course title or title part the question uses doesn't count ("is
    Foundations of Data Science hard?" hits "data"). A question that names a professor, a
    course code or a whole course title is offered only site_help.NAMED_TOPICS."""
    hits = site_help.matches(q)
    if not hits or not names:
        return hits
    # Each whitespace-free token folds to one word or none, so spans over the folded words
    # map back to the tokens as typed, which site_help matches on ("isn't listed").
    tokens = [t for t in _DASHES.sub(" ", q).split() if search_fold(t)]
    spans = _title_spans([search_fold(t) for t in tokens], names)
    named = bool(mentions(q, names)) or any(whole for _i, _j, whole in spans)
    if spans:
        inside = {k for i, j, _whole in spans for k in range(i, j)}
        q = " ".join("_" if k in inside else t for k, t in enumerate(tokens))
    if named:
        return site_help.matches(q, only=site_help.NAMED_TOPICS)
    return site_help.matches(q) if spans else hits


def _after_title(q, m):
    """The word right before match m is a title ("prof guha")."""
    before = re.findall(r"[\w]+", q[:m.start()])
    return bool(before) and search_fold(before[-1]) in _TITLES


def _not_first(q, m):
    return bool(re.search(r"\w", q[:m.start()]))


def _reads_as_name(q, m, token):
    """strict mode: a surname counts only where it reads as a name: capitalised as typed
    (not as the question's first word, which is capitalised anyway), possessive ("guha's"),
    or right after a title ("prof guha")."""
    if _POSSESSIVE.search(m.group().rstrip(".")) or _after_title(q, m):
        return True
    return _not_first(q, m) and token[:1].isupper()


def _marked_as_name(q, m, token):
    """A surname that is an everyday word counts only when marked as a name: right after a
    title ("Prof West"), or a capitalised possessive past the first word ("what about West's
    exams"), since "this semester's" or a question's first word proves nothing."""
    if _after_title(q, m):
        return True
    return (bool(_POSSESSIVE.search(m.group().rstrip(".")))
            and token[:1].isupper() and _not_first(q, m))


def mentions(q, names, strict=False):
    """The professors and courses q names, as hints in the order they appear: course codes
    as the catalog writes them ("CS3500"), surnames as typed ("Guha"). At most two, as the
    classifier gives. strict: a surname counts only where it reads as a name (_reads_as_name).
    A surname that is an everyday word counts only when marked as one (_marked_as_name)."""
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
        if len(word) < 2 or word not in surnames:
            continue
        if word in _COMMON_WORDS:
            if not _marked_as_name(q, m, token):
                continue
        elif strict and not _reads_as_name(q, m, token):
            continue
        found.append((m.start(), token))
    hints, seen = [], set()
    for _pos, hint in sorted(found):
        if hint.lower() not in seen:
            seen.add(hint.lower())
            hints.append(hint)
    return hints[:2]
