import type { HTMLAttributes } from 'react'
import { cn } from '../../lib/utils'

export function Card({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'rounded-2xl bg-white ring-1 ring-zinc-200/80 shadow-[0_1px_2px_rgba(16,24,40,0.04)]',
        className,
      )}
      {...rest}
    />
  )
}
