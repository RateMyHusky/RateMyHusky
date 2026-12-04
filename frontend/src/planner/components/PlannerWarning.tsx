import { AlertTriangle, AlertOctagon, HelpCircle } from 'lucide-react'
import type { PlannerWarningItem } from '../types'
import { cn } from '../lib/utils'

const SEVERITY_CONFIG = {
  warning: { icon: AlertTriangle, classes: 'bg-amber-50 text-amber-700 ring-amber-100' },
  conflict: { icon: AlertOctagon, classes: 'bg-red-50 text-red-700 ring-red-100' },
  review: { icon: HelpCircle, classes: 'bg-sky-50 text-sky-700 ring-sky-100' },
} as const

export function PlannerWarning({ warning, compact = false }: { warning: PlannerWarningItem; compact?: boolean }) {
  const { icon: Icon, classes } = SEVERITY_CONFIG[warning.severity]

  return (
    <div className={cn('flex items-start gap-2 rounded-lg px-2.5 py-2 text-xs leading-snug ring-1 ring-inset', classes)}>
      <Icon className="mt-0.5 size-3.5 shrink-0" />
      <div>
        {!compact && <p className="font-medium">{warning.title}</p>}
        <p className={cn(compact && 'font-medium')}>{warning.detail}</p>
      </div>
    </div>
  )
}
