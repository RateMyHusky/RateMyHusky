import { clsx, type ClassValue } from 'clsx'

/** Merge class names, dropping falsy values. (No Tailwind-conflict resolution needed here —
 * we don't mix conflicting utilities on the same element in this codebase.) */
export function cn(...inputs: ClassValue[]) {
  return clsx(inputs)
}

let idCounter = 0
export function makeId(prefix: string) {
  idCounter += 1
  return `${prefix}-${Date.now().toString(36)}-${idCounter}`
}

export function creditLabel(credits: number) {
  return `${credits} ${credits === 1 ? 'credit' : 'credits'}`
}

/** Text colour for a 1–5 professor rating. */
export function ratingTone(rating: number | null | undefined) {
  if (rating == null) return 'text-zinc-400'
  if (rating >= 4) return 'text-emerald-700'
  if (rating >= 3) return 'text-amber-700'
  return 'text-red-700'
}
