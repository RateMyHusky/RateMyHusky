import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'

interface CourseDrawerContextValue {
  selectedCourseId: string | null
  openCourse: (courseId: string) => void
  closeCourse: () => void
}

const CourseDrawerContext = createContext<CourseDrawerContextValue | null>(null)

export function CourseDrawerProvider({ children }: { children: ReactNode }) {
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(null)

  const value = useMemo<CourseDrawerContextValue>(
    () => ({
      selectedCourseId,
      openCourse: (courseId: string) => setSelectedCourseId(courseId),
      closeCourse: () => setSelectedCourseId(null),
    }),
    [selectedCourseId],
  )

  return <CourseDrawerContext.Provider value={value}>{children}</CourseDrawerContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useCourseDrawer() {
  const ctx = useContext(CourseDrawerContext)
  if (!ctx) throw new Error('useCourseDrawer must be used within CourseDrawerProvider')
  return ctx
}
