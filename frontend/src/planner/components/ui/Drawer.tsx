import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'

export function Drawer({
  open,
  onOpenChange,
  title,
  eyebrow,
  side = 'right',
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  eyebrow?: ReactNode
  side?: 'left' | 'right'
  children: ReactNode
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[1px] data-[state=open]:animate-fade-in" />
        <Dialog.Content
          className={`planner fixed bottom-0 top-[61px] ${side === 'left' ? 'left-0' : 'right-0'} z-50 flex w-full max-w-md flex-col overflow-y-auto bg-white shadow-2xl focus:outline-none data-[state=open]:animate-slide-up`}
          aria-describedby={undefined}
        >
          <div className="sticky top-0 z-10 flex items-start justify-between border-b border-zinc-100 bg-white px-6 py-5">
            <div>
              {eyebrow}
              <Dialog.Title className="text-lg font-semibold text-zinc-900">{title}</Dialog.Title>
            </div>
            <Dialog.Close aria-label="Close" className="rounded-md p-1.5 text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-600">
              <X className="size-4" />
            </Dialog.Close>
          </div>
          <div className="flex-1 px-6 py-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
