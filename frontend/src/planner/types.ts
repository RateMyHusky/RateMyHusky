// Core domain types for the RMH Planner: plans, semesters and courses, plus catalog requirement trees.

export type CourseStatus = 'completed' | 'in-progress' | 'planned'

/** Where a piece of information in the UI came from — shown as a provenance badge. */
export type ProvenanceSource = 'audit' | 'catalog' | 'student' | 'needs-review'

export type RequirementTag =
  | 'Major Requirement'
  | 'Math Requirement'
  | 'Writing Requirement'
  | 'General Education'
  | 'Elective'

/** The professor a student picked for a course, kept as a snapshot so cards don't refetch. */
export interface ChosenProfessor {
  slug: string | null
  name: string
  rating: number | null
  difficulty: number | null
  numRatings: number
}

export interface Course {
  id: string
  code: string
  title: string
  credits: number
  status: CourseStatus
  source: ProvenanceSource
  requirement?: RequirementTag
  prereqCodes?: string[]
  /** Free-text catalog prerequisites, for courses added from search. */
  prerequisites?: string
  description?: string
  catalogRef?: string
  professor?: ChosenProfessor
}

export type SemesterKind = 'fall' | 'spring' | 'summerA' | 'summerB'

export interface Semester {
  id: string
  term: string
  year: number
  kind: SemesterKind
  isCoop: boolean
  status: CourseStatus
  courseIds: string[]
}

export interface StudentInfo {
  name: string
  studentIdMasked: string
  degree: string
  /** Set for plans started from scratch. */
  college?: string
  /** A concentration title from the program's requirements, when the major has them. */
  concentration?: string
  campus: string
  catalogYear: string
  planName: string
}

export type WarningSeverity = 'warning' | 'conflict' | 'review'

export interface PlannerWarningItem {
  id: string
  severity: WarningSeverity
  title: string
  detail: string
  semesterId?: string
  courseId?: string
}

export interface SearchCourse {
  code: string
  title: string
  credits: number
  department: string
  description: string
  /** Catalog prerequisite text, shown as-is. */
  prerequisites: string
}

/** One self-contained plan. A student can keep several and mark one as their current plan. */
export interface Plan {
  id: string
  name: string
  student: StudentInfo
  coursesById: Record<string, Course>
  semesters: Semester[]
}

// The catalog's requirements for a program, as scraper/program_requirements.py parses them.
export interface ReqAlt {
  /** Compact codes ("CS2000"); several mean all of them, a course and its lab. */
  codes: string[]
  title: string
}
export interface ReqRange {
  subject: string
  min: number
  except: string[]
}
export interface ReqOption {
  alts?: ReqAlt[]
  range?: ReqRange
  text?: string
  hours?: number | null
}
export type ReqItem =
  | { k: 'course'; alts: ReqAlt[]; hours: number | null }
  | {
      k: 'choose'
      n: number | null
      needHours: number | null
      hours: number | null
      label: string
      options: ReqOption[]
      notes: string[]
    }
  | { k: 'credits'; hours: number; text: string }
  | { k: 'note'; text: string }
export interface ReqArea {
  title: string | null
  items: ReqItem[]
}
export interface ReqSection {
  title: string
  areas: ReqArea[]
}
export interface ProgramRequirements {
  college: string
  edition: string
  url: string
  totalHours: number | null
  sections: ReqSection[]
  concentrations: ReqSection[]
}
