import { CheckCircle2, Info, X } from 'lucide-react'
import { usePlannerStore } from '../../store/usePlannerStore'
import { cn } from '../../lib/utils'

export function ToastStack() {
  const toasts = usePlannerStore((s) => s.toasts)
  const dismissToast = usePlannerStore((s) => s.dismissToast)

  if (toasts.length === 0) return null

  return (
    <div className="planner pointer-events-none fixed bottom-5 right-5 z-[100] flex w-full max-w-sm flex-col gap-2">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={cn(
            'animate-slide-up pointer-events-auto flex items-start gap-2.5 rounded-xl bg-[#2a2a2a] px-4 py-3 text-sm text-[#fff] shadow-xl',
          )}
        >
          {toast.tone === 'success' ? (
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" />
          ) : (
            <Info className="mt-0.5 size-4 shrink-0 text-accent-300" />
          )}
          <p className="flex-1 leading-snug">{toast.message}</p>
          <button
            type="button"
            onClick={() => dismissToast(toast.id)}
            className="text-zinc-400 transition-colors hover:text-[#fff]"
          >
            <X className="size-3.5" />
          </button>
        </div>
      ))}
    </div>
  )
}
