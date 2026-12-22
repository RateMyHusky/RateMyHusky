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
    r"\b(?:scary|scared|scare|terrifying|terrified|intimidat\w*|nice|rude|unkind|friendly|"
    r"unfriendly|condescending|arrogant|caring|approachable|unapproachable|sweet|nasty|jerk|"
    r"impatient|respectful|disrespectful|belittl\w*)\b", re.I)
# "mean" as a trait ("is Walter Schnyder mean?"), not the verb ("what does a B+ mean", "what
# does she mean by shells") or the statistic ("the mean grade").
_MEAN = re.compile(r"\bmean\b(?!\s+(?:grade|score|rating|gpa|average|of)\b)", re.I)
_MEAN_VERB = re.compile(r"\b(?:does|do|did|would|will)\b[^?.!]*\bmean\b", re.I)

def asks_about_demeanor(question):
    q = question or ""
    return bool(_DEMEANOR.search(q) or (_MEAN.search(q) and not _MEAN_VERB.search(q)))


# Words a review about how a professor treats students tends to use, for the any-word search
# (to_tsquery stems each). The question's own words are ANDed, so "is X scary?" alone finds
# few of the reviews that say "belittles questions" or "condescending".
DEMEANOR_TSQUERY = ("intimidating | scary | rude | condescending | belittle | demeaning | mean | "
                    "dismissive | laughs | harsh | approachable | kind | nice | caring | respectful")
# Added to the question for the vector search, so it leans the same way.
DEMEANOR_FOCUS = (" How does the professor treat students: intimidating, rude, condescending, "
                  "belittling questions, or approachable and kind?")
