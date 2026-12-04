"""Degree requirements for the planner: program_requirements.json, keyed by programs.json name.

The file is scraped from each program's catalog page by
scraper/program_requirements_scrape.py. Loaded once, on first use: it is a few
megabytes that only the planner reads.
"""

import json
import pathlib
import threading

_PATH = pathlib.Path(__file__).parent / "program_requirements.json"
_lock = threading.Lock()
_programs = None


def programs():
    """{name: requirements}; empty when the file hasn't been built yet."""
    global _programs
    with _lock:
        if _programs is None:
            try:
                _programs = json.loads(_PATH.read_text(encoding="utf-8"))["programs"]
            except FileNotFoundError:
                _programs = {}
        return _programs


def get(name):
    return programs().get(name)
