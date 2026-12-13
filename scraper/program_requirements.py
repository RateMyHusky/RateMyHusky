"""Parsing a program page's Program Requirements tab — no transport, no I/O.

Every undergraduate program page on catalog.northeastern.edu carries its
requirements in `#programrequirementstextcontainer` as `<h2>` sections, each
holding a `table.sc_courselist`. The rows, as measured on 2026-11-20 against
the Computer Science BSCS page:

  tr.areaheader            a sub-heading inside the table ("Computer Science Fundamental Courses")
  tr (codecol, hourscol)   a course, or "CS 2000 and CS 2001" (a course and its lab, taken together)
  tr.orclass               "or CS 4535": an alternative to the row above it
  tr (span.courselistcomment)
                           a prose row: "Complete two of the following not already taken: 8"
                           opens a group whose options are the rows below it, until the next
                           heading or the next "Complete ..." row. Other prose is a note.
                           "CS 2300 or higher, except CS 5010" is a range option inside a group.

Concentrations are `<h3>` blocks after the main sections, each with its own table.

Course codes leave here compact ("CS2000") like catalog_courses.code, never with
the catalog's NBSP. The tree is the parse of the page and nothing more: what a
student has satisfied is decided by the planner, which knows their courses.
"""

import html as html_module
import re

from catalog_api import clean

HEADING = re.compile(r"<(?P<tag>h2|h3)\b[^>]*>(?P<body>.*?)</(?P=tag)>", re.S | re.I)
TABLE = re.compile(r'<table class="sc_courselist">(?P<body>.*?)</table>', re.S)
ROW = re.compile(r'<tr class="(?P<classes>[^"]*)">(?P<body>.*?)</tr>', re.S)
CELL = re.compile(r'<td\b(?P<attrs>[^>]*)>(?P<body>.*?)</td>', re.S)
CODE_LINK = re.compile(r'<a [^>]*title="(?P<code>[A-Z][A-Z&\-]*[\s ]+\d{3,4}[A-Z]?)"', re.I)
TAGS = re.compile(r"<[^>]+>")
TOTAL_HOURS = re.compile(r"(\d+)\s+total semester hours required")

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
# "Complete two of the following not already taken", "Complete 2 of the following".
COMPLETE_N = re.compile(r"^Complete\s+(?P<n>\d+|one|two|three|four|five|six)\s+of\s+the\s+following", re.I)
# "Complete 12 semester hours from within the following options".
COMPLETE_HOURS_OF = re.compile(
    r"^Complete\s+(?P<hours>\d+)\s+semester\s+hours\s+(?:from|of)\s+.*following", re.I)
# "Complete 36 semester hours of general electives."
COMPLETE_HOURS = re.compile(r"^Complete\s+(?P<hours>\d+)\s+semester\s+hours\b", re.I)
RANGE = re.compile(
    r"^(?P<subject>[A-Z][A-Z&\-]*)\s+(?P<min>\d{4})\s+or\s+higher(?:,?\s+except\s+(?P<except>.+))?$", re.I)
CODE_IN_TEXT = re.compile(r"[A-Z][A-Z&\-]*\s+\d{3,4}[A-Z]?")


def compact(code):
    """'CS\\xa01200' -> 'CS1200'."""
    return re.sub(r"\s+", "", code.replace(" ", " ")).upper()


def text_of(fragment):
    return clean(html_module.unescape(TAGS.sub(" ", fragment)))


def hours_of(text):
    """First number in '4', '8-9', '1,2'; None for an empty cell."""
    match = re.search(r"\d+(?:\.\d+)?", text or "")
    if not match:
        return None
    number = float(match.group(0))
    return int(number) if number.is_integer() else number


def parse_range(text):
    match = RANGE.match(text)
    if not match:
        return None
    excluded = [compact(code) for code in CODE_IN_TEXT.findall(match.group("except") or "")]
    return {"subject": compact(match.group("subject")), "min": int(match.group("min")), "except": excluded}


def _row_cells(body):
    return [(m.group("attrs"), m.group("body")) for m in CELL.finditer(body)]


def _course_row(classes, cells):
    """(codes, title, hours, is_or) for a course row, else None."""
    if not cells or "codecol" not in cells[0][0]:
        return None
    codes = [compact(m.group("code")) for m in CODE_LINK.finditer(cells[0][1])]
    if not codes:
        return None
    titles = text_of(cells[1][1]) if len(cells) > 1 else ""
    hours = hours_of(text_of(cells[2][1])) if len(cells) > 2 else None
    return codes, titles, hours, "orclass" in classes


def parse_table(table_html):
    """[area] where area = {"title": str|None, "items": [...]} for one course-list table."""
    areas = [{"title": None, "items": []}]
    group = None   # the open "Complete N of the following" item; options append to it

    def items():
        return areas[-1]["items"]

    for row in ROW.finditer(table_html):
        classes, body = row.group("classes"), row.group("body")
        if "hidden" in classes:
            continue
        cells = _row_cells(body)
        if "areaheader" in classes:
            areas.append({"title": text_of(body), "items": []})
            group = None
            continue

        course = _course_row(classes, cells)
        if course:
            codes, title, hours, is_or = course
            alt = {"codes": codes, "title": title}
            if is_or:
                # An alternative to the row above: the open group's last option, else the last item.
                if group and group["options"]:
                    group["options"][-1]["alts"].append(alt)
                elif items() and items()[-1]["k"] == "course":
                    items()[-1]["alts"].append(alt)
            elif group is not None:
                group["options"].append({"alts": [alt], "hours": hours})
            else:
                items().append({"k": "course", "alts": [alt], "hours": hours})
            continue

        comment = re.search(r'<span class="courselistcomment[^"]*">(?P<text>.*?)</span>', body, re.S)
        if not comment:
            continue
        text = text_of(comment.group("text"))
        hours = hours_of(text_of(cells[-1][1])) if len(cells) > 1 else None

        n_match = COMPLETE_N.match(text)
        hours_of_match = COMPLETE_HOURS_OF.match(text)
        if n_match:
            word = n_match.group("n").lower()
            n = int(word) if word.isdigit() else NUMBER_WORDS[word]
            group = {"k": "choose", "n": n, "needHours": None, "hours": hours, "label": text,
                     "options": [], "notes": []}
            items().append(group)
        elif hours_of_match:
            group = {"k": "choose", "n": None, "needHours": int(hours_of_match.group("hours")),
                     "hours": hours, "label": text, "options": [], "notes": []}
            items().append(group)
        elif COMPLETE_HOURS.match(text):
            items().append({"k": "credits", "hours": int(COMPLETE_HOURS.match(text).group("hours")),
                            "text": text})
            group = None
        elif group is not None and (parse_range(text) or "commentindent" in comment.group(0)):
            parsed = parse_range(text)
            if parsed:
                group["options"].append({"range": parsed, "text": text})
            else:
                group["notes"].append(text)
        elif group is not None:
            group["notes"].append(text)
        else:
            items().append({"k": "note", "text": text})

    return [a for a in areas if a["items"] or a["title"]]


def parse_requirements(page_html):
    """The requirements tree for one program page, or None when it has no Program Requirements tab.

    {"totalHours": int|None,
     "sections": [{"title", "areas": [{"title", "items"}]}],
     "concentrations": [{"title", "areas"}]}
    """
    start = page_html.find('id="programrequirementstextcontainer"')
    if start < 0:
        return None
    body = page_html[start:]
    sections, concentrations = [], []
    # Walk headings and tables in page order: a table belongs to the nearest heading before it.
    events = sorted(
        [(m.start(), "h", m) for m in HEADING.finditer(body)] +
        [(m.start(), "t", m) for m in TABLE.finditer(body)], key=lambda e: e[0])
    current = None   # ("section"|"concentration", title)
    for _, kind, match in events:
        if kind == "h":
            title = text_of(match.group("body"))
            tag = match.group("tag").lower()
            current = ("concentration" if tag == "h3" else "section", title)
            continue
        if current is None:
            continue
        areas = parse_table(match.group("body"))
        if not areas:
            continue
        target = concentrations if current[0] == "concentration" else sections
        if target and target[-1]["title"] == current[1]:
            target[-1]["areas"].extend(areas)    # two tables under one heading
        else:
            target.append({"title": current[1], "areas": areas})
    if not sections and not concentrations:
        return None
    total = TOTAL_HOURS.search(text_of(body))
    return {"totalHours": int(total.group(1)) if total else None,
            "sections": sections, "concentrations": concentrations}
