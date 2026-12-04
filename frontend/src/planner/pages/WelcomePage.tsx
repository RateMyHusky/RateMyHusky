import { useState } from 'react'
import { PlanSetupModal } from '../components/PlanSetupModal'
import { Button } from '../components/ui/Button'
import { usePlannerStore } from '../store/usePlannerStore'

/** First visit: no plans yet, so the only thing to do is set one up. */
export function WelcomePage() {
  const createPlan = usePlannerStore((s) => s.createPlan)
  const [open, setOpen] = useState(false)
  return (
    <div className="planner flex min-h-screen w-full items-center justify-center bg-page px-4 pb-16 pt-[calc(61px+4rem)]">
      <div className="mx-auto max-w-xl text-center">
        <h1 className="text-3xl font-semibold tracking-tight text-zinc-900">
          Compare professors while building your degree audit
        </h1>
        <p className="mt-2 text-zinc-500">
          RMH Planner: lay out every semester, see what your major still needs, and pick the best professor for each course.
        </p>
        <Button variant="primary" className="mt-6" onClick={() => setOpen(true)}>
          Create your plan
        </Button>
      </div>
      {open && <PlanSetupModal start="blank" onCreate={createPlan} onClose={() => setOpen(false)} />}
    </div>
  )
}
