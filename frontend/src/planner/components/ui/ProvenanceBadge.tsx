import { FileCheck2, BookOpen, UserPen, AlertTriangle } from 'lucide-react'
import { Badge } from './Badge'
import type { ProvenanceSource } from '../../types'

const CONFIG: Record<ProvenanceSource, { label: string; tone: 'accent' | 'blue' | 'neutral' | 'amber'; icon: React.ReactNode }> = {
  audit: { label: 'Imported from audit', tone: 'accent', icon: <FileCheck2 className="size-3" /> },
  catalog: { label: 'Catalog', tone: 'blue', icon: <BookOpen className="size-3" /> },
  student: { label: 'Student entered', tone: 'neutral', icon: <UserPen className="size-3" /> },
  'needs-review': { label: 'Needs review', tone: 'amber', icon: <AlertTriangle className="size-3" /> },
}

export function ProvenanceBadge({ source, className }: { source: ProvenanceSource; className?: string }) {
  const config = CONFIG[source]
  return (
    <Badge tone={config.tone} icon={config.icon} className={className}>
      {config.label}
    </Badge>
  )
}
