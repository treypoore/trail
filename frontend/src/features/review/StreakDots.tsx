import { Check } from 'lucide-react'

import { cn } from '@/lib/utils'

const DAY_LABELS = [
  '6 days ago',
  '5 days ago',
  '4 days ago',
  '3 days ago',
  '2 days ago',
  'Yesterday',
  'Today',
]

/** Seven days, oldest to today. A check mark (not just color) marks a day with reviews. */
export function StreakDots({ days }: { days: boolean[] }) {
  const last7 = days.slice(-7)
  const count = last7.filter(Boolean).length
  const offset = 7 - last7.length
  return (
    <ul
      aria-label={`Reviewed on ${count} of the last 7 days`}
      className="flex items-center gap-1.5"
    >
      {last7.map((on, i) => (
        <li
          key={i}
          className={cn(
            'grid size-6 place-items-center rounded-full border',
            on
              ? 'border-primary bg-primary text-primary-foreground'
              : 'border-border bg-background',
          )}
        >
          {on ? <Check className="size-3.5" aria-hidden="true" /> : null}
          <span className="sr-only">
            {DAY_LABELS[i + offset]}: {on ? 'reviewed' : 'no reviews'}
          </span>
        </li>
      ))}
    </ul>
  )
}
