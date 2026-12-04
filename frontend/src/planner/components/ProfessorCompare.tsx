import { useState } from 'react'
import { Check, ExternalLink, Star } from 'lucide-react'
import { Badge } from './ui/Badge'
import { Button } from './ui/Button'
import type { PlannerProfessor } from '../../api/api'
import { useCourseProfessors } from '../lib/courseProfessors'
import { cn } from '../lib/utils'
import type { ChosenProfessor } from '../types'

const MAX_COMPARE = 3
const FEW_REVIEWS = 5

type SortKey = 'recent' | 'rating' | 'easiest' | 'reviews'

const SORTS: { key: SortKey; label: string }[] = [
  { key: 'recent', label: 'Recently taught' },
  { key: 'rating', label: 'Highest rated' },
  { key: 'easiest', label: 'Easiest' },
  { key: 'reviews', label: 'Most reviews' },
]

/** Unmatched instructors have no slug, so they're keyed by name. */
const keyOf = (p: PlannerProfessor) => p.slug ?? `name:${p.name}`

function sortProfessors(list: PlannerProfessor[], sort: SortKey) {
  const byRating = (a: PlannerProfessor, b: PlannerProfessor) => (b.rating ?? -1) - (a.rating ?? -1)
  const copy = [...list]
  if (sort === 'rating') return copy.sort(byRating)
  if (sort === 'easiest') return copy.sort((a, b) => (a.difficulty ?? 99) - (b.difficulty ?? 99))
  if (sort === 'reviews') return copy.sort((a, b) => b.numRatings - a.numRatings)
  return copy.sort((a, b) => Number(b.taughtRecently) - Number(a.taughtRecently) || b.numRatings - a.numRatings)
}

const fmt = (n: number | null, digits = 1) => (n == null ? '—' : n.toFixed(digits))

/** Without `onChoose` the list is read-only (e.g. browsing a course that isn't in the plan yet). */
export function ProfessorCompare({
  code,
  chosen,
  onChoose,
}: {
  code: string
  chosen?: ChosenProfessor
  onChoose?: (professor: ChosenProfessor | null) => void
}) {
  const professors = useCourseProfessors(code)
  const [sort, setSort] = useState<SortKey>('recent')
  const [picked, setPicked] = useState<string[]>([])
  const chosenKey = chosen ? (chosen.slug ?? `name:${chosen.name}`) : null

  if (professors === undefined) return <p className="text-sm text-zinc-400">Loading professors…</p>
  if (professors === null) return <p className="text-sm text-zinc-500">Couldn't load professor data right now.</p>
  if (professors.length === 0) {
    return <p className="text-sm text-zinc-500">No professor history for {code} yet.</p>
  }

  const sorted = sortProfessors(professors, sort)
  const comparing = sorted.filter((p) => picked.includes(keyOf(p)))

  const togglePicked = (key: string) =>
    setPicked((cur) => (cur.includes(key) ? cur.filter((k) => k !== key) : cur.length < MAX_COMPARE ? [...cur, key] : cur))

  const choose = (p: PlannerProfessor) =>
    onChoose?.(
      keyOf(p) === chosenKey
        ? null
        : { slug: p.slug, name: p.name, rating: p.rating, difficulty: p.difficulty, numRatings: p.numRatings },
    )

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-zinc-400">
          Tick up to {MAX_COMPARE} to compare side by side.
        </p>
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as SortKey)}
          className="rounded-md bg-white px-2 py-1 text-xs text-zinc-600 ring-1 ring-inset ring-zinc-200"
          aria-label="Sort professors"
        >
          {SORTS.map((s) => (
            <option key={s.key} value={s.key}>
              {s.label}
            </option>
          ))}
        </select>
      </div>

      <ul className="space-y-2">
        {sorted.map((p) => {
          const key = keyOf(p)
          const isPicked = picked.includes(key)
          const isChosen = key === chosenKey
          return (
            <li
              key={key}
              className={cn(
                'rounded-xl p-3 ring-1 ring-inset',
                isChosen ? 'bg-accent-50 ring-accent-200' : 'bg-white ring-zinc-100',
              )}
            >
              <div className="flex items-start gap-2.5">
                <input
                  type="checkbox"
                  checked={isPicked}
                  onChange={() => togglePicked(key)}
                  disabled={!isPicked && picked.length >= MAX_COMPARE}
                  className="mt-1 size-3.5 accent-[#d6394c]"
                  aria-label={`Compare ${p.name}`}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <p className="truncate text-sm font-medium text-zinc-800">{p.name}</p>
                    {p.taughtRecently && <Badge tone="green">Taught recently</Badge>}
                    {p.numRatings > 0 && p.numRatings < FEW_REVIEWS && <Badge tone="amber">Few reviews</Badge>}
                  </div>
                  <p className="mt-0.5 text-xs text-zinc-500">
                    {p.numRatings === 0 ? (
                      'No reviews of this course yet'
                    ) : (
                      <>
                        <Star className="mr-0.5 inline size-3 -translate-y-px fill-current text-amber-700" />
                        {fmt(p.rating)} · difficulty {fmt(p.difficulty)} · {p.numRatings} review
                        {p.numRatings === 1 ? '' : 's'}
                      </>
                    )}
                  </p>
                  {p.lastTerm && <p className="text-xs text-zinc-400">Last taught {p.lastTerm}</p>}
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  {p.slug && (
                    <a
                      href={`/professors/${p.slug}`}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-md p-1.5 text-zinc-300 transition-colors hover:text-zinc-500"
                      aria-label={`Open ${p.name} on RateMyHusky`}
                    >
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                  {onChoose && (
                    <Button
                      size="sm"
                      variant={isChosen ? 'secondary' : 'primary'}
                      icon={isChosen ? <Check className="size-3.5" /> : undefined}
                      onClick={() => choose(p)}
                    >
                      {isChosen ? 'Chosen' : 'Choose'}
                    </Button>
                  )}
                </div>
              </div>
            </li>
          )
        })}
      </ul>

      {comparing.length >= 2 && <CompareTable professors={comparing} />}
    </div>
  )
}

type Metric = {
  label: string
  value: (p: PlannerProfessor) => number | null
  show: (p: PlannerProfessor) => string
  /** Which direction wins; the winner is bolded. */
  best: 'high' | 'low'
}

const METRICS: Metric[] = [
  { label: 'Rating', value: (p) => p.rating, show: (p) => fmt(p.rating), best: 'high' },
  { label: 'Difficulty', value: (p) => p.difficulty, show: (p) => fmt(p.difficulty), best: 'low' },
  {
    label: 'Would take again',
    value: (p) => p.wouldTakeAgainPct,
    show: (p) => (p.wouldTakeAgainPct == null ? '—' : `${Math.round(p.wouldTakeAgainPct)}%`),
    best: 'high',
  },
  { label: 'Reviews', value: (p) => p.numRatings, show: (p) => String(p.numRatings), best: 'high' },
  {
    label: 'Avg class size',
    value: () => null,
    show: (p) => (p.avgClassSize == null ? '—' : String(Math.round(p.avgClassSize))),
    best: 'low',
  },
]

function CompareTable({ professors }: { professors: PlannerProfessor[] }) {
  return (
    <div className="overflow-x-auto rounded-xl ring-1 ring-inset ring-zinc-200">
      <table className="w-full text-left text-xs">
        <thead>
          <tr className="bg-zinc-50 text-zinc-500">
            <th className="px-3 py-2 font-medium" />
            {professors.map((p) => (
              <th key={keyOf(p)} className="px-3 py-2 font-medium text-zinc-800">
                {p.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {METRICS.map((m) => {
            const values = professors.map((p) => m.value(p)).filter((v): v is number => v != null)
            const target = values.length > 1 ? (m.best === 'high' ? Math.max(...values) : Math.min(...values)) : null
            return (
              <tr key={m.label} className="border-t border-zinc-100">
                <td className="px-3 py-2 text-zinc-400">{m.label}</td>
                {professors.map((p) => (
                  <td
                    key={keyOf(p)}
                    className={cn('px-3 py-2 text-zinc-600', target != null && m.value(p) === target && 'font-semibold text-emerald-700')}
                  >
                    {m.show(p)}
                  </td>
                ))}
              </tr>
            )
          })}
          <tr className="border-t border-zinc-100">
            <td className="px-3 py-2 text-zinc-400">Recent terms</td>
            {professors.map((p) => (
              <td key={keyOf(p)} className="px-3 py-2 text-zinc-600">
                {p.recentTerms.length ? p.recentTerms.join(', ') : (p.lastTerm ?? '—')}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  )
}
