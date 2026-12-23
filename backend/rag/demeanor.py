"""Questions about what a professor is like as a person ("is she scary?"): the answer
prompt adds an instruction for them (chat_answer.DEMEANOR_NOTE) and retrieval also searches
for reviews about how the professor treats students (chat_retrieve.fetch_evidence)."""
import re

# A question about what a professor is like as a person ("is she scary?", "is he mean?"). The
# system prompt's "begin with Yes or No" won over a rule there: "is Oyelaran scary?" got "No,
# students say she can seem intimidating but is approachable [1][4]" from her two kindest
# reviews while about seven others say she belittles questions. So the server spots these
# questions with a word list and puts the instruction right after the question.
_DEMEANOR = re.compile(
    r"\b(?:scary|terrifying|intimidat\w*|rude|unkind|friendly|"
    r"unfriendly|condescending|arrogant|caring|approachable|unapproachable|nasty|jerk|"
    r"impatient|respectful|disrespectful|belittl\w*)\b", re.I)
# Words that are about the professor only when said of a person ("is he nice?", "is Rachlin
# sweet?"), not on their own ("would be nice to know if he curves", "I'm scared of the final").
_OF_PERSON = re.compile(
    r"\b(?:is|are|was|were)\s+(?!(?:the|this|that|it|its|there)\b)\w+(?:\s+\w+)?\s+"
    r"(?:(?:so|really|very|too|kind of|actually)\s+)?(?:nice|sweet)\b", re.I)
# "mean" as a trait ("is Walter Schnyder mean?"), not the verb ("what does a B+ mean", "what
# does she mean by shells"), the statistic ("the mean grade", "the mean on his midterms", "the
# exam mean was 60"), or how someone treats a group ("is he mean to women?", a discrimination
# question rather than demeanor).
_MEAN = re.compile(
    r"(?<!\bthe )(?<!\ba )(?<!\bclass )(?<!\bexam )(?<!\bmidterm )(?<!\bfinal )(?<!\bquiz )"
    r"\bmean\b(?!\s+(?:grade|score|rating|gpa|average|of)\b)"
    r"(?!\s+to\s+(?:women|men|girls|boys|guys|female|male|international|minorit|black|asian|"
    r"hispanic|latin|gay|lgbt|queer|muslim|jewish|non-native)\w*)"
    # "trans" on its own or "transgender", not "transfer students".
    r"(?!\s+to\s+trans(?:gender)?\b)", re.I)
_MEAN_VERB = re.compile(r"\b(?:does|do|did|would|will)\b[^?.!]*\bmean\b", re.I)

# A trait word is about something else when a thing, not a person, is the nearest subject
# before it ("are the exams scary?", "is the workload mean?", "is the professor of this class
# scary?" errs this way too), when a thing follows it ("a rude amount of homework", "scary
# exams"), or when it is part of a hyphenated word ("beginner-friendly"). Review on #308.
_THING = (r"exams?|finals?|midterms?|tests?|quiz(?:zes)?|class(?:es)?|course(?:s|work)?|"
          r"workload|homework|hw|grading|lectures?|assignments?|projects?|labs?|psets?|"
          r"problem sets?|amount|material|content|syllabus")
_THING_RE = re.compile(rf"\b(?:{_THING})\b", re.I)
_PERSON_RE = re.compile(r"\b(?:he|she|they|him|her|them|professor|prof|teacher|instructor|"
                        r"lecturer|ta)\b", re.I)
_THING_AFTER = re.compile(rf"\s+(?:{_THING})\b", re.I)
_CLAUSE = re.compile(r"[,;.!?]")


def _said_of_a_person(q, m):
    start, end = m.span()
    if q[start - 1:start] == "-" or q[end:end + 1] == "-":
        return False
    if _THING_AFTER.match(q, end):
        return False
    before = _CLAUSE.split(q[:start])[-1]
    things = [t.end() for t in _THING_RE.finditer(before)]
    if not things:
        return True
    people = [t.end() for t in _PERSON_RE.finditer(before)]
    return bool(people) and max(people) > max(things)


def asks_about_demeanor(question):
    q = question or ""
    hits = list(_DEMEANOR.finditer(q)) + list(_OF_PERSON.finditer(q))
    if not _MEAN_VERB.search(q):
        hits += list(_MEAN.finditer(q))
    return any(_said_of_a_person(q, m) for m in hits)


# Words a review about how a professor treats students tends to use, for the any-word search
# (to_tsquery stems each). The question's own words are ANDed, so "is X scary?" alone finds
# few of the reviews that say "belittles questions" or "condescending".
DEMEANOR_TSQUERY = ("intimidating | scary | rude | condescending | belittle | demeaning | mean | "
                    "dismissive | laughs | harsh | approachable | kind | nice | caring | respectful")
# Added to the question for the vector search, so it leans the same way.
DEMEANOR_FOCUS = (" How does the professor treat students: intimidating, rude, condescending, "
                  "belittling questions, or approachable and kind?")
