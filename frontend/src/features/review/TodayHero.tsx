import { Flame, Play } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorState } from '@/components/ErrorState'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

import { useReviewStats } from './api'
import { StreakDots } from './StreakDots'

/** The Today hero: what's due, what's new, a way in, and the 7-day streak. */
export function TodayHero() {
  const stats = useReviewStats()

  if (stats.isPending) {
    return (
      <section
        aria-label="Today's review"
        aria-busy="true"
        className="rounded-xl border bg-card p-5 shadow-xs sm:p-6"
      >
        <Skeleton className="h-9 w-40" />
        <Skeleton className="mt-3 h-4 w-56" />
        <Skeleton className="mt-6 h-11 w-full sm:w-40" />
      </section>
    )
  }
  if (stats.isError) {
    return (
      <ErrorState
        title="Couldn't load today's reviews"
        description="Check your connection and try again."
        onRetry={() => void stats.refetch()}
        retrying={stats.isFetching}
      />
    )
  }

  const { due_today, new_available, streak, streak_days } = stats.data
  const canStart = due_today + new_available > 0

  return (
    <section
      aria-labelledby="today-hero-heading"
      className="rounded-xl border bg-card p-5 shadow-xs sm:p-6"
    >
      <h2 id="today-hero-heading" className="sr-only">
        Today's review
      </h2>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-4xl font-semibold tracking-tight tabular-nums">
            {due_today}
            <span className="ml-2 text-base font-normal text-muted-foreground">
              {due_today === 1 ? 'card due' : 'cards due'}
            </span>
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            {new_available} new {new_available === 1 ? 'card' : 'cards'} ready to learn
          </p>
        </div>
        <div className="grid gap-2 sm:justify-items-end">
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Flame className="size-4" aria-hidden="true" />
            <span>
              {streak} day{streak === 1 ? '' : 's'} streak
            </span>
          </div>
          <StreakDots days={streak_days} />
        </div>
      </div>
      <div className="mt-6">
        {canStart ? (
          <Button asChild className="h-11 w-full sm:h-10 sm:w-auto">
            <Link to="/review">
              <Play aria-hidden="true" />
              Start review
            </Link>
          </Button>
        ) : (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
            <Button disabled className="h-11 w-full sm:h-10 sm:w-auto">
              <Play aria-hidden="true" />
              Start review
            </Button>
            <p className="text-sm text-muted-foreground">
              You're all caught up. Add a source below and Trail will write new cards.
            </p>
          </div>
        )}
      </div>
    </section>
  )
}
