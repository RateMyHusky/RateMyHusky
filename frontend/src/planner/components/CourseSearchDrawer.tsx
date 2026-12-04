import { Drawer } from './ui/Drawer'
import { CourseSearchPanel } from './CourseSearchPanel'

export function CourseSearchDrawer({
  open,
  onOpenChange,
  initialQuery,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Pre-fills the search box, e.g. with a course the degree audit says is missing. */
  initialQuery?: string
}) {
  return (
    <Drawer open={open} onOpenChange={onOpenChange} title="Add a course" side="left">
      <CourseSearchPanel initialQuery={initialQuery} />
    </Drawer>
  )
}
