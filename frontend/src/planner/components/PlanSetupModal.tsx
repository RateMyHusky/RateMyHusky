import { useState } from 'react'
import { ArrowLeft, ChevronRight, Search } from 'lucide-react'
import { Modal } from './ui/Modal'
import { Button } from './ui/Button'
import { COLLEGES, majorsForCollege, type Major } from '../data/majors'
import type { NewPlanInput } from '../store/usePlannerStore'

type Step = 'college' | 'major' | 'details'

const TITLES: Record<Step, string> = {
  college: 'Which college are you in?',
  major: 'What is your major?',
  details: 'When are you studying?',
}

const inputClass =
  'w-full rounded-lg border border-zinc-200 bg-white px-3.5 py-2.5 text-sm outline-none focus:border-accent-400 focus:ring-2 focus:ring-accent-100'

function academicYearStart() {
  const now = new Date()
  return now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
}

/**
 * College, then major, then the plan's name and (for a blank plan) the years it
 * covers. `withTimeline` is off for a copy, which keeps the source's semesters.
 */
export function PlanSetupModal({
  start,
  onCreate,
  onClose,
}: {
  start: NewPlanInput['start']
  onCreate: (input: NewPlanInput) => void
  onClose: () => void
}) {
  const withTimeline = start === 'blank'
  const [step, setStep] = useState<Step>('college')
  const [college, setCollege] = useState<string | null>(null)
  const [major, setMajor] = useState<Major | null>(null)
  const [filter, setFilter] = useState('')
  const [name, setName] = useState('')
  const thisYear = academicYearStart()
  const [startYear, setStartYear] = useState(thisYear)
  const [endYear, setEndYear] = useState(thisYear + 4)

  const q = filter.trim().toLowerCase()
  const majors = college ? majorsForCollege(college).filter((m) => !q || m.name.toLowerCase().includes(q)) : []

  const startYears = Array.from({ length: 9 }, (_, i) => thisYear - 7 + i)
  const endYears = Array.from({ length: 8 }, (_, i) => startYear + 1 + i)

  function changeStartYear(year: number) {
    setStartYear(year)
    // Keep the graduation year in range, and default it to a four-year plan.
    setEndYear(year + 4)
  }

  function back() {
    setStep(step === 'details' ? 'major' : 'college')
  }

  function submit() {
    if (!college || !major) return
    onCreate({
      name,
      start,
      college: major.college,
      major: major.name,
      ...(withTimeline && { startYear, endYear }),
    })
    onClose()
  }

  return (
    <Modal open onOpenChange={(open) => !open && onClose()} title={TITLES[step]} maxWidthClassName="max-w-md">
      {step === 'college' && (
        <ul className="space-y-1.5">
          {COLLEGES.map((c) => (
            <li key={c}>
              <button
                type="button"
                onClick={() => {
                  setCollege(c)
                  setMajor(null)
                  setFilter('')
                  setStep('major')
                }}
                className="flex w-full items-center justify-between rounded-lg px-3.5 py-2.5 text-left text-sm font-medium text-zinc-800 ring-1 ring-inset ring-zinc-100 transition-colors hover:bg-accent-50 hover:ring-accent-200"
              >
                {c}
                <ChevronRight className="size-4 text-zinc-300" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {step === 'major' && college && (
        <div className="space-y-3">
          <p className="text-xs text-zinc-400">{college}</p>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-zinc-400" />
            <input
              autoFocus
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Search majors"
              aria-label="Search majors"
              className={`${inputClass} pl-9`}
            />
          </div>
          <ul role="listbox" aria-label="Major" className="max-h-72 overflow-y-auto rounded-lg ring-1 ring-inset ring-zinc-100">
            {majors.length === 0 && <li className="px-3 py-3 text-sm text-zinc-400">No majors match "{filter}".</li>}
            {majors.map((m) => (
              <li key={m.name} role="option" aria-selected={false}>
                <button
                  type="button"
                  onClick={() => {
                    setMajor(m)
                    setStep('details')
                  }}
                  className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm text-zinc-700 transition-colors hover:bg-zinc-50"
                >
                  <span>{m.name}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {step === 'details' && major && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
        >
          <p className="rounded-lg bg-zinc-50 px-3.5 py-2.5 text-sm text-zinc-600">{major.name}</p>
          {withTimeline && (
            <div className="grid grid-cols-2 gap-3">
              <label className="text-xs font-semibold uppercase tracking-wide text-zinc-400">
                Started
                <select
                  value={startYear}
                  onChange={(e) => changeStartYear(Number(e.target.value))}
                  className={`${inputClass} mt-1.5 font-normal normal-case tracking-normal text-zinc-800`}
                >
                  {startYears.map((y) => (
                    <option key={y} value={y}>Fall {y}</option>
                  ))}
                </select>
              </label>
              <label className="text-xs font-semibold uppercase tracking-wide text-zinc-400">
                Graduating
                <select
                  value={endYear}
                  onChange={(e) => setEndYear(Number(e.target.value))}
                  className={`${inputClass} mt-1.5 font-normal normal-case tracking-normal text-zinc-800`}
                >
                  {endYears.map((y) => (
                    <option key={y} value={y}>Spring {y}</option>
                  ))}
                </select>
              </label>
            </div>
          )}
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Plan name (optional)"
            aria-label="Plan name"
            className={inputClass}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={onClose}>Cancel</Button>
            <Button variant="primary" type="submit">Create plan</Button>
          </div>
        </form>
      )}

      {step !== 'college' && (
        <button
          type="button"
          onClick={back}
          className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-zinc-500 hover:text-zinc-800"
        >
          <ArrowLeft className="size-3.5" /> Back
        </button>
      )}
    </Modal>
  )
}
