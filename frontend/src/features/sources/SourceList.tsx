import { FileText, Link2, Mic, TvMinimalPlay, type LucideIcon } from 'lucide-react'
import { Link } from 'react-router'

import { Skeleton } from '@/components/ui/skeleton'

import { formatAddedDate, KIND_LABELS, plural, sourceTitle } from './status'
import { StatusChip } from './StatusChip'
import type { SourceKind, SourceOut } from './types'

export const KIND_ICONS: Record<SourceKind, LucideIcon> = {
  article_url: Link2,
  youtube_url: TvMinimalPlay,
  text_note: FileText,
  transcript: Mic,
}

export function SourceList({ sources, label }: { sources: SourceOut[]; label: string }) {
  return (
    <ul aria-label={label} className="divide-y overflow-hidden rounded-xl border bg-card">
      {sources.map((source) => (
        <SourceRow key={source.id} source={source} />
      ))}
    </ul>
  )
}

function SourceRow({ source }: { source: SourceOut }) {
  const KindIcon = KIND_ICONS[source.kind]
  const added = formatAddedDate(source.created_at)
  return (
    <li className="relative flex flex-col gap-2 px-4 py-3.5 transition-colors focus-within:bg-accent/40 hover:bg-accent/40 sm:flex-row sm:items-center sm:gap-4 sm:px-5">
      <div className="flex min-w-0 flex-1 items-start gap-3">
        <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground">
          <KindIcon className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <Link
            to={`/library/${source.id}`}
            className="line-clamp-2 font-medium break-words after:absolute after:inset-0 focus-visible:outline-none after:focus-visible:rounded-none after:focus-visible:ring-[3px] after:focus-visible:ring-ring/50 after:focus-visible:ring-inset"
          >
            {sourceTitle(source)}
          </Link>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {KIND_LABELS[source.kind]}
            {added ? <> · Added {added}</> : null}
            {source.status === 'ready' ? (
              <>
                {' '}
                · {plural(source.concept_count, 'concept', 'concepts')} ·{' '}
                {plural(source.card_count, 'question', 'questions')}
              </>
            ) : null}
          </p>
        </div>
      </div>
      <StatusChip status={source.status} className="ml-11 sm:ml-0" />
    </li>
  )
}

export function SourceListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div
      className="divide-y overflow-hidden rounded-xl border bg-card"
      aria-busy="true"
      aria-label="Loading sources"
      role="status"
    >
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-3 px-4 py-4 sm:px-5">
          <Skeleton className="size-8 shrink-0" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-3 w-1/3" />
          </div>
          <Skeleton className="hidden h-5 w-20 rounded-full sm:block" />
        </div>
      ))}
    </div>
  )
}
