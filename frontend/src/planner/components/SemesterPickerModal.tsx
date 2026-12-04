import { Modal } from './ui/Modal'
import { useActivePlan } from '../store/usePlannerStore'
import { creditLabel } from '../lib/utils'

export function SemesterPickerModal({
  open,
  onOpenChange,
  excludeSemesterId,
  onSelect,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  excludeSemesterId?: string
  onSelect: (semesterId: string) => void
}) {
  const plan = useActivePlan()
  const semesters = plan?.semesters ?? []
  const coursesById = plan?.coursesById ?? {}

  const eligible = semesters.filter(
    (s) => s.status === 'planned' && !s.isCoop && s.id !== excludeSemesterId,
  )

  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Which semester?" maxWidthClassName="max-w-sm">
      <div className="space-y-2">
        {eligible.length === 0 && (
          <p className="text-sm text-zinc-500">No open future semesters are available to place this course in.</p>
        )}
        {eligible.map((semester) => {
          const credits = semester.courseIds.reduce((sum, id) => sum + (coursesById[id]?.credits ?? 0), 0)
          return (
            <button
              key={semester.id}
              type="button"
              onClick={() => onSelect(semester.id)}
              className="flex w-full items-center justify-between rounded-lg px-3.5 py-2.5 text-left text-sm ring-1 ring-inset ring-zinc-100 transition-colors hover:bg-accent-50 hover:ring-accent-200"
            >
              <span className="font-medium text-zinc-800">{semester.term}</span>
              <span className="text-xs text-zinc-400">{creditLabel(credits)}</span>
            </button>
          )
        })}
      </div>
    </Modal>
  )
}
