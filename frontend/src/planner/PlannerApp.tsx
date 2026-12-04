import { Navigate, Route, Routes } from 'react-router-dom'
import './planner.css'
import { PlannerPage } from './pages/PlannerPage'
import { WelcomePage } from './pages/WelcomePage'
import { usePlannerStore } from './store/usePlannerStore'

// Mounted at /planner/* — everything lives on this one page.
function PlannerHome() {
  const hasPlans = usePlannerStore((s) => s.plans.length > 0)
  return hasPlans ? <PlannerPage /> : <WelcomePage />
}

export default function PlannerApp() {
  return (
    <Routes>
      <Route index element={<PlannerHome />} />
      <Route path="*" element={<Navigate to="/planner" replace />} />
    </Routes>
  )
}
