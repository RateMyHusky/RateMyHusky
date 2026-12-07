import { useState } from 'react'
import { Search } from 'lucide-react'
import { Modal } from './ui/Modal'
import { Button } from './ui/Button'
import { MAJORS } from '../data/majors'
import { usePlannerStore } from '../store/usePlannerStore'

/** Sets the active plan's major, for plans whose major isn't one the catalog lists (imported ones). */
export function MajorPicker({ trigger }: { trigger: string }) {
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState('')
  const setPlanMajor = usePlannerStore((s) => s.setPlanMajor)
  const q = filter.trim().toLowerCase()
  const matches = MAJORS.filter((m) => !q || m.name.toLowerCase().includes(q)).slice(0, 40)

  return (
    <>
      <Button size="sm" variant="primary" onClick={() => setOpen(true)}>
        {trigger}
      </Button>
      <Modal open={open} onOpenChange={setOpen} title="Choose your major" maxWidthClassName="max-w-md">
        <div className="space-y-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-zinc-400" />
            <input
              autoFocus
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Search majors"
              aria-label="Search majors"
              className="w-full rounded-lg border border-zinc-200 bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-accent-400 focus:ring-2 focus:ring-accent-100"
            />
          </div>
          <ul className="max-h-72 overflow-y-auto rounded-lg ring-1 ring-inset ring-zinc-100">
            {matches.length === 0 && <li className="px-3 py-3 text-sm text-zinc-400">No majors match "{filter}".</li>}
            {matches.map((m) => (
              <li key={m.name}>
                <button
                  type="button"
                  onClick={() => {
                    setPlanMajor(m.college, m.name)
                    setOpen(false)
                  }}
                  className="flex w-full flex-col px-3 py-2 text-left transition-colors hover:bg-zinc-50"
                >
                  <span className="text-sm text-zinc-700">{m.name}</span>
                  <span className="text-[11px] text-zinc-400">{m.college}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </Modal>
    </>
  )
}
