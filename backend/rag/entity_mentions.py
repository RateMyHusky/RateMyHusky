"""Does a question name a professor or a course? A cheap check with no LLM call, made on the
words of the question against the catalog: a course code the catalog has ("CS 3500",
"ds3000"), a course title ("Foundations of Data Science"), or a word that is a professor's
surname ("Guha").

Site help uses it to stay out of the way (site_help_hits): "summarize the reviews for Guha"
contains the help keyword "review" but is a question about a professor, not about the site.
A help keyword inside a course title or a distinctive part of one ("data" in "is data
science hard?") doesn't count either, but a part alone ("computer science", "co op") is too
common to say the question is about a course, so the question's other help words still do.
The Ask path takes its names from here first (ask_mentions) and from the LLM classifier
second. A name the catalog leaves little doubt about is "strong": a course code, a whole
course title, a professor's first and last name, or a surname right after a title ("Prof
Guha"). A surname that only reads as a name (capitalised mid-question, possessive) is
"weak", used only when the classifier names no one, since a wrong match there answers
about the wrong professor.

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
# Name suffixes the surname is the word before ("John Smith Jr." is a Smith).
_NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})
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


def _name_tokens(name):
    """(folded, as typed) words of a professor's name, without a trailing suffix ("Jr.")."""
    shown = [w for w in str(name or "").split() if search_fold(w)]
    while len(shown) > 1 and search_fold(shown[-1]).replace(" ", "") in _NAME_SUFFIXES:
        shown.pop()
    return [search_fold(w) for w in shown], shown


def load_names(query_fn):
    """From the catalog: "surnames" (folded professor surnames), "full_names" (folded first
    and last name, and the whole name), "display" (those folded names -> as the catalog
    writes them, for a hint typed in lower case), "codes" (squashed upper-case course codes,
    "CS3500"), "titles" and "title_parts" (folded whole course titles and distinctive parts
    of them, _title_phrases), "title_max_words" (the longest title, in words), and
    "title_hints" (a whole title -> the hint the Ask path resolves: the course's code, or the
    title as the catalog writes it when several courses share it or another title contains
    it, so the Ask path offers the choice).
    For rag.name_match: "professors" (slug, name, department, name_key, total_reviews, folded
    name), "professors_by_initial" (them by the surname's first letter), "first_names", and
    "courses" (a whole title -> its [(code, name)])."""
    surnames, full_names, professors, display = set(), set(), [], {}
    for row in query_fn("SELECT slug, name, department, name_key, total_reviews "
                        "FROM professors_catalog", ()) or []:
        folded, shown = _name_tokens(row.get("name"))
        if folded:
            surnames.add(folded[-1])
            display.setdefault(folded[-1], shown[-1])
            professors.append({"slug": row.get("slug"), "name": row.get("name"),
                               "department": row.get("department"),
                               "name_key": row.get("name_key"),
                               "total_reviews": row.get("total_reviews"),
                               "folded": " ".join(folded)})
        if len(folded) >= 2:
            full_names.add(f"{folded[0]} {folded[-1]}")
            full_names.add(" ".join(folded))
            display.setdefault(f"{folded[0]} {folded[-1]}", f"{shown[0]} {shown[-1]}")
            display.setdefault(" ".join(folded), " ".join(shown))
    by_initial = {}
    for p in professors:
        by_initial.setdefault(p["folded"].split()[-1][:1], []).append(p)
    codes, parts, courses = set(), set(), {}
    for row in query_fn("SELECT code, name FROM course_catalog", ()) or []:
        code = re.sub(r"\s+", "", (row.get("code") or "")).upper()
        codes.add(code)
        whole, title_parts = _title_phrases(row.get("name"))
        if whole:
            courses.setdefault(whole, []).append((code, row.get("name")))
        parts |= title_parts
    codes.discard("")
    title_hints = {}
    for whole, rows in courses.items():
        distinct = {c for c, _n in rows if c}
        # "Data Science" is DS2000's whole title and part of "Foundations of Data Science":
        # the title, so resolution lists both, not the code that pins one.
        title_hints[whole] = (distinct.pop() if len(distinct) == 1 and whole not in parts
                              else rows[0][1])
    titles = set(courses)
    parts -= titles        # a phrase that is some course's whole title names that course
    return {"surnames": surnames, "full_names": full_names, "display": display, "codes": codes,
            "titles": titles, "title_parts": parts, "title_hints": title_hints,
            "title_max_words": max((len(t.split()) for t in titles), default=0),
            "professors": professors, "professors_by_initial": by_initial,
            "first_names": {p["folded"].split()[0] for p in professors
                            if len(p["folded"].split()) >= 2},
            "courses": courses}


def _title_spans(words, names):
    """(start, end, whole) spans of the folded question words that are a catalog course
    title (whole=True) or a distinctive part of one."""
    titles = names.get("titles") or set()
    parts = names.get("title_parts") or set()
    if not titles and not parts:
        return []
    # No title is longer than the longest one: without this cap the spans of a long
    # question grow with the cube of its words.
    longest = max(names.get("title_max_words")
                  or max((len(t.split()) for t in titles), default=0), _TITLE_MAX_WORDS)
    spans = []
    for i in range(len(words)):
        for j in range(i + 2, min(len(words), i + longest) + 1):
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
    """A surname that is an everyday word counts only when marked as a name, and capitalised
    as one: right after a title ("Prof West", not "the professor page"), or a capitalised
    possessive past the first word ("what about West's exams"), since "this semester's" or a
    question's first word proves nothing."""
    if not token[:1].isupper():
        return False
    return _after_title(q, m) or (bool(_POSSESSIVE.search(m.group().rstrip(".")))
                                  and _not_first(q, m))


_WORD = re.compile(r"[^\W\d_][\w'’.-]*")


def _full_name(q, m, full_names):
    """(start, text) of a first-and-last (or whole) catalog name ending at surname match m,
    as typed ("Olin Guha"), or None. Only spaces may separate the words."""
    if not full_names:
        return None
    prev = list(_WORD.finditer(q[:m.start()]))[-2:]
    end = len(_POSSESSIVE.sub("", m.group().rstrip("'’.-")))
    for k in (2, 1):
        words = prev[-k:]
        if len(words) < k or any(q[a.end():b.start()].strip() for a, b in
                                 zip(words, words[1:] + [m])):
            continue
        text = q[words[0].start():m.start() + end]
        if search_fold(text) in full_names:
            return words[0].start(), text
    return None


def _as_catalog(text, names):
    """A name typed all in lower case ("prof guha"), as the catalog writes it ("Guha")."""
    if not text.islower():
        return text
    return (names.get("display") or {}).get(search_fold(text), text)


def _scan(q, names, strict, with_titles=False):
    """[(start, end, hint, text, strong)] for what q names, in no particular order."""
    found = []
    codes = names.get("codes") or set()
    for m in _COURSE_CODE.finditer(q):
        code = (m.group(1) + m.group(2)).upper()
        if code in codes:
            found.append((m.start(), m.end(), code, m.group(), True))
    surnames = names.get("surnames") or set()
    full_names = names.get("full_names") or set()
    for m in _WORD.finditer(q):
        token = _POSSESSIVE.sub("", m.group().strip("'’.-"))     # "Guha's" -> "Guha"
        word = search_fold(token)
        if len(word) < 2 or word not in surnames:
            continue
        full = _full_name(q, m, full_names)
        # "will young" and "will smith teach" are phrases; "Will Young" may be a professor.
        if full and (full[1][:1].isupper()
                     or not any(w in _COMMON_WORDS for w in search_fold(full[1]).split())):
            found.append((full[0], full[0] + len(full[1]), _as_catalog(full[1], names),
                          full[1], True))
            continue
        if word in _COMMON_WORDS:
            if not _marked_as_name(q, m, token):
                continue
        elif strict and not _reads_as_name(q, m, token):
            continue
        found.append((m.start(), m.end(), _as_catalog(token, names), token,
                      _after_title(q, m)))
    if with_titles and names.get("titles"):
        hints = names.get("title_hints") or {}
        toks = [t for t in re.finditer(r"\S+", _DASHES.sub(" ", q)) if search_fold(t.group())]
        for i, j, whole in _title_spans([search_fold(t.group()) for t in toks], names):
            if whole:
                a, b = toks[i].start(), toks[j - 1].end()
                text = q[a:b].rstrip("?!.,;:'\"’")
                found.append((a, a + len(text), hints.get(" ".join(
                    search_fold(t.group()) for t in toks[i:j]), text), text, True))
    # A mention inside a longer one ("Guha" in "Olin Guha", "Data" in a title) is that one.
    found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
    kept = []
    for f in found:
        if not any(k[0] <= f[0] and f[1] <= k[1] for k in kept):
            kept.append(f)
    return kept


def _distinct_hints(found):
    out, seen = [], set()
    for f in found:
        if f[2].lower() not in seen:
            seen.add(f[2].lower())
            out.append(f)
    return out


def mentions(q, names, strict=False):
    """The professors and courses q names, as hints in the order they appear: course codes
    as the catalog writes them ("CS3500"), surnames as typed ("Guha"), or a first and last
    name as typed ("Olin Guha"). At most two, as the classifier gives. strict: a surname
    counts only where it reads as a name (_reads_as_name). A surname that is an everyday word
    counts only when marked as one (_marked_as_name)."""
    if not q or not names:
        return []
    return [f[2] for f in _distinct_hints(_scan(q, names, strict))][:2]


def ask_mentions(q, names):
    """For the Ask path: what q names, in order, as {"hint", "text", "strong"} (the module
    docstring says what is strong). Whole course titles count here, as their course code
    when only one course has that title. Surnames are read strictly (_reads_as_name)."""
    if not q or not names or len(q) > site_help.MAX_QUERY_LEN:
        return []      # the gate turns a question this long away unread
    return [{"hint": f[2], "text": f[3], "strong": f[4]}
            for f in _distinct_hints(_scan(q, names, True, with_titles=True))]
