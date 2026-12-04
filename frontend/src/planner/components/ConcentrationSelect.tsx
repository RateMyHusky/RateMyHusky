import { usePlannerStore } from '../store/usePlannerStore'
import type { ProgramRequirements } from '../types'

/** Lets a student pick which concentration's courses to check, for majors that have them. */
export function ConcentrationSelect({ program, value }: { program: ProgramRequirements; value?: string }) {
  const setConcentration = usePlannerStore((s) => s.setConcentration)
  if (program.concentrations.length === 0) return null
  return (
    <label className="block text-xs text-zinc-500">
      Concentration
      <select
        value={value ?? ''}
        onChange={(e) => setConcentration(e.target.value || null)}
        className="mt-1 block w-full rounded-lg bg-white px-2.5 py-1.5 text-sm text-zinc-700 ring-1 ring-inset ring-zinc-200"
      >
        <option value="">Not chosen yet</option>
        {program.concentrations.map((c) => (
          <option key={c.title} value={c.title}>
            {c.title.replace(/ Concentration$/, '')}
          </option>
        ))}
      </select>
    </label>
  )
}
