import { CircleAlert, CircleCheck, Clock, Loader2, PenLine, type LucideIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

import { isInProgress, STATUS_LABELS } from './status'
import type { SourceStatus } from './types'

interface Tone {
  icon: LucideIcon
  className: string
  spin?: boolean
}

function toneFor(status: SourceStatus): Tone {
  switch (status) {
    case 'ready':
      return { icon: CircleCheck, className: 'border-emerald-200 bg-emerald-50 text-emerald-800' }
    case 'needs_input':
      return { icon: PenLine, className: 'border-amber-200 bg-amber-50 text-amber-900' }
    case 'failed':
      return { icon: CircleAlert, className: 'border-red-200 bg-red-50 text-red-800' }
    case 'queued':
      return { icon: Clock, className: 'border-border bg-muted text-foreground' }
    default:
      return { icon: Loader2, className: 'border-sky-200 bg-sky-50 text-sky-900', spin: true }
  }
}

interface StatusChipProps {
  status: SourceStatus
  /** Announce status changes to screen readers (default true). */
  live?: boolean
  className?: string
}

/** Icon + friendly label, so color is never the only signal. */
export function StatusChip({ status, live = true, className }: StatusChipProps) {
  const { icon: Icon, className: tone, spin } = toneFor(status)
  const label = STATUS_LABELS[status]
  return (
    <span
      aria-live={live ? 'polite' : undefined}
      aria-atomic={live ? true : undefined}
      data-status={status}
      data-in-progress={isInProgress(status) || undefined}
      className={cn(
        'inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap',
        tone,
        className,
      )}
    >
      <Icon className={cn('size-3.5', spin && 'motion-safe:animate-spin')} aria-hidden="true" />
      <span>
        <span className="sr-only">Status: </span>
        {label}
      </span>
    </span>
  )
}
