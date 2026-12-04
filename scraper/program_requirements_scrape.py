"""Build the degree-requirements file the planner checks a student's plan against.

Re-run by hand when the catalog changes (new edition, new programs), after
programs_scrape.py:

    python scraper/program_requirements_scrape.py             # the current edition
    python scraper/program_requirements_scrape.py --archives  # plus the archived ones (~15 min each)

It walks the same pages programs_scrape.py does (the sitemap, every page under a
college whose title is "<Name>, <Degree> (<Campus>)") and, for each major, parses
the Program Requirements tab (program_requirements.py). Names are the ones in
programs.json, so a student's profile major looks its requirements up directly.
The Boston and Oakland pages of one major are one entry: the first page found wins.
With --archives, a major that only an older edition lists (Data Science, BS) gets
the requirements of the newest edition that has it.

Writes backend/program_requirements.json: {"programs": {name: {...}}}. Commit it.
"""

import json
import os
import sys
from datetime import date

import requests

import programs_scrape
from catalog_scrape import CatalogClient
from program_requirements import parse_requirements

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = os.path.join(REPO, "backend", "program_requirements.json")
MIN_PROGRAMS = 150   # ~340 majors in the current edition; far fewer means the page layout changed


class ThinCatalog(Exception):
    """Too few programs had parseable requirements: write nothing."""


def scrape_edition(fetch, prefix="", sitemap="/sitemap.xml"):
    """[(name, college, page path, requirements)] for every major in one edition."""
    college_names = programs_scrape.colleges(fetch(prefix + "/undergraduate/"), prefix)
    found, gone = [], 0
    for path in programs_scrape.program_paths(fetch(sitemap), college_names, prefix):
        try:
            html = fetch(path)
        except requests.HTTPError as err:
            if err.response is None or err.response.status_code not in (404, 410):
                raise
            gone += 1
            continue
        program = programs_scrape.parse_program_page(html)
        if not program or program[0] != "major":
            continue
        requirements = parse_requirements(html)
        if requirements:
            page = path[len(prefix):]
            found.append((program[1], college_names[page.split("/")[2]], path, requirements))
    if gone:
        print(f"{prefix or 'current'}: skipped {gone} program pages that returned 404/410", file=sys.stderr)
    return found


def build(fetch, archive_years=(), min_programs=MIN_PROGRAMS):
    editions = [("current", scrape_edition(fetch))]
    for year in archive_years:
        editions.append((year, scrape_edition(fetch, f"/archive/{year}", f"/archive/{year}/sitemap.xml")))
    programs = {}
    for label, found in editions:   # newest first: the first page for a name wins
        for name, college, path, requirements in found:
            programs.setdefault(name, {"college": college, "edition": label, "url": programs_scrape.BASE + path,
                                       **requirements})
    current = len({name for name, *_ in editions[0][1]})
    if current < min_programs:
        raise ThinCatalog(f"found requirements for {current} majors in the current edition, "
                          f"expected at least {min_programs}")
    return {"source": programs_scrape.SOURCE, "copied": date.today().isoformat(),
            "programs": dict(sorted(programs.items()))}


def main(argv):
    archives = programs_scrape.ARCHIVE_YEARS if "--archives" in argv else ()
    try:
        result = build(CatalogClient()._get, archives)
    except ThinCatalog as thin:
        print(f"ABORTED: {thin}\nNothing was written.", file=sys.stderr)
        return 1
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    print(f"{len(result['programs'])} programs with requirements")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
