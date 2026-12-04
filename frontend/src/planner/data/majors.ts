// Majors and their colleges come from the catalog scrape (scraper/programs_scrape.py), the same
// list the student-profile picker uses, so a plan's major names match the requirements file.
import programs from '../../data/programs.json'

export interface Major {
  /** As the catalog titles it: "Computer Science, BSCS". */
  name: string
  college: string
}

export const MAJORS: Major[] = programs.majors

/** Colleges that have at least one major, alphabetical. */
export const COLLEGES: string[] = [...new Set(MAJORS.map((m) => m.college))].sort()

export function majorsForCollege(college: string): Major[] {
  return MAJORS.filter((m) => m.college === college).sort((a, b) => a.name.localeCompare(b.name))
}
