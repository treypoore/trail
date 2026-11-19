import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ExternalLink, FileQuestion, Loader2, RotateCw, Trash2 } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { ConceptDrawer } from '@/features/concepts/ConceptDrawer'
import { SourceConcepts } from '@/features/concepts/ConceptChips'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import {
  sourceKeys,
  useDeleteSource,
  useRetrySource,
  useSource,
  useUpdateSource,
} from '@/features/sources/api'
import { KIND_ICONS } from '@/features/sources/SourceList'
import {
  formatAddedDate,
  isInProgress,
  KIND_LABELS,
  MAX_SOURCE_CHARS,
  numberFormat,
  plural,
  requestErrorMessage,
  sourceTitle,
  statusMessage,
} from '@/features/sources/status'
import { StatusChip } from '@/features/sources/StatusChip'
import type { SourceDetail } from '@/features/sources/api'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

export function SourceDetailPage() {
  const { id = '' } = useParams()
  const source = useSource(id)

  if (source.isPending) return <DetailSkeleton />
  if (source.isError) {
    if (source.error instanceof ApiError && source.error.status === 404) {
      return (
        <>
          <BackLink />
          <EmptyState
            icon={FileQuestion}
            title="Source not found"
            description="It may have been deleted, or the link is wrong."
            action={
              <Button asChild variant="outline">
                <Link to="/library">Go to your library</Link>
              </Button>
            }
          />
        </>
      )
    }
    return (
      <>
        <BackLink />
        <ErrorState
          title="Couldn't load this source"
          description="Something went wrong on our side or your connection dropped."
          onRetry={() => void source.refetch()}
          retrying={source.isFetching}
        />
      </>
    )
  }
  return <SourceDetailView source={source.data} />
}

function BackLink() {
  return (
    <Link
      to="/library"
      className="mb-4 inline-flex items-center gap-1.5 rounded-md text-sm text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      <ArrowLeft className="size-4" aria-hidden="true" />
      Library
    </Link>
  )
}

function DetailSkeleton() {
  return (
    <div role="status" aria-busy="true" aria-label="Loading source" className="grid gap-4">
      <Skeleton className="h-4 w-20" />
      <Skeleton className="h-8 w-2/3" />
      <Skeleton className="h-4 w-1/3" />
      <Skeleton className="h-40 w-full" />
    </div>
  )
}

function SourceDetailView({ source }: { source: SourceDetail }) {
  const KindIcon = KIND_ICONS[source.kind]
  const added = formatAddedDate(source.created_at)
  const message = statusMessage(source)

  return (
    <article className="grid gap-6">
      <div>
        <BackLink />
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 space-y-2">
            <h1 className="text-2xl font-semibold tracking-tight break-words md:text-3xl">
              {sourceTitle(source)}
            </h1>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted-foreground">
              <StatusChip status={source.status} />
              <span className="inline-flex items-center gap-1.5">
                <KindIcon className="size-4" aria-hidden="true" />
                {KIND_LABELS[source.kind]}
              </span>
              {added ? <span>Added {added}</span> : null}
            </div>
            {source.url ? (
              <a
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex max-w-full items-center gap-1.5 rounded-sm text-sm text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                <span className="truncate">{source.url}</span>
                <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="sr-only">(opens in a new tab)</span>
              </a>
            ) : null}
          </div>
          <DeleteSourceButton source={source} />
        </div>
      </div>

      {isInProgress(source.status) ? (
        <p className="rounded-xl border bg-card p-4 text-sm text-muted-foreground">
          Trail is processing this source. This page updates automatically; you can leave and come
          back.
        </p>
      ) : null}

      {source.status === 'needs_input' ? (
        <NeedsTranscriptPanel source={source} message={message} />
      ) : null}

      {source.status === 'failed' ? <FailedPanel source={source} message={message} /> : null}

      {source.status === 'ready' ? (
        <dl className="grid grid-cols-2 gap-3 sm:max-w-md">
          <Stat label="Concepts" value={source.concept_count} />
          <Stat label="Questions" value={source.card_count} />
        </dl>
      ) : null}

      {source.status === 'ready' ? <SourceConcepts sourceId={source.id} /> : null}

      {source.text_preview ? (
        <section aria-labelledby="text-preview" className="grid gap-2">
          <div className="flex items-baseline justify-between gap-3">
            <h2 id="text-preview" className="text-base font-semibold">
              Text preview
            </h2>
            {source.char_count ? (
              <span className="text-xs text-muted-foreground">
                {plural(source.char_count, 'character', 'characters')} total
              </span>
            ) : null}
          </div>
          {/* Scrollable, so it must be keyboard-focusable (axe scrollable-region-focusable). */}
          <p
            tabIndex={0}
            className="max-h-96 overflow-y-auto rounded-xl border bg-card p-4 text-sm leading-relaxed whitespace-pre-wrap focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
          >
            {source.text_preview}
            {source.text_truncated ? '…' : null}
          </p>
        </section>
      ) : null}
      <ConceptDrawer />
    </article>
  )
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border bg-card p-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-2xl font-semibold tabular-nums">{numberFormat.format(value)}</dd>
    </div>
  )
}

function NeedsTranscriptPanel({
  source,
  message,
}: {
  source: SourceDetail
  message: string | null
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState<string | null>(null)
  const update = useUpdateSource(source.id)
  const textId = useId()
  const counterId = useId()
  const errorId = useId()
  const over = text.length > MAX_SOURCE_CHARS
  const heading = source.kind === 'youtube_url' ? 'Needs transcript' : 'Needs your input'

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!text.trim()) {
      setError('Paste the transcript first.')
      return
    }
    if (over) {
      setError(
        `That's ${numberFormat.format(text.length)} characters. The limit is ${numberFormat.format(MAX_SOURCE_CHARS)}.`,
      )
      return
    }
    update.mutate({ text }, { onSuccess: () => setText('') })
  }

  const submitError = update.isError
    ? requestErrorMessage(update.error, "We couldn't save that. Please try again.")
    : null

  return (
    <section
      aria-labelledby="needs-input-heading"
      className="grid gap-4 rounded-xl border border-amber-200 bg-amber-50/60 p-4 sm:p-5"
    >
      <div className="space-y-1">
        <h2 id="needs-input-heading" className="text-base font-semibold">
          {heading}
        </h2>
        {message ? <p className="text-sm">{message}</p> : null}
      </div>
      <form noValidate onSubmit={onSubmit} className="grid gap-2">
        <Label htmlFor={textId}>Transcript</Label>
        <Textarea
          id={textId}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Paste the transcript here…"
          aria-invalid={error || over ? true : undefined}
          aria-describedby={cn(counterId, error && errorId)}
          className="h-48 field-sizing-fixed resize-y bg-background"
        />
        <p
          id={counterId}
          className={cn(
            'text-right text-xs tabular-nums',
            over ? 'font-medium text-destructive' : 'text-muted-foreground',
          )}
        >
          {numberFormat.format(text.length)} / {numberFormat.format(MAX_SOURCE_CHARS)} characters
        </p>
        {error || submitError ? (
          <p id={errorId} role="alert" className="text-sm text-destructive">
            {error ?? submitError}
          </p>
        ) : null}
        <Button type="submit" className="h-11 sm:w-fit" disabled={update.isPending}>
          {update.isPending ? (
            <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
          ) : null}
          {update.isPending ? 'Sending…' : 'Continue'}
        </Button>
      </form>
    </section>
  )
}

function FailedPanel({ source, message }: { source: SourceDetail; message: string | null }) {
  const retry = useRetrySource(source.id)
  return (
    <section
      aria-labelledby="failed-heading"
      className="flex flex-col gap-3 rounded-xl border border-red-200 bg-red-50/60 p-4 sm:flex-row sm:items-center sm:p-5"
    >
      <div className="flex-1 space-y-1">
        <h2 id="failed-heading" className="text-base font-semibold">
          We couldn't process this source
        </h2>
        {message ? <p className="text-sm">{message}</p> : null}
        {retry.isError ? (
          <p role="alert" className="text-sm text-destructive">
            {requestErrorMessage(retry.error, "Retry didn't start. Please try again in a moment.")}
          </p>
        ) : null}
      </div>
      <Button
        variant="outline"
        className="h-11 bg-background sm:h-9"
        onClick={() => retry.mutate()}
        disabled={retry.isPending}
      >
        <RotateCw
          className={cn(retry.isPending && 'motion-safe:animate-spin')}
          aria-hidden="true"
        />
        {retry.isPending ? 'Retrying…' : 'Retry'}
      </Button>
    </section>
  )
}

function DeleteSourceButton({ source }: { source: SourceDetail }) {
  const [open, setOpen] = useState(false)
  const remove = useDeleteSource(source.id)
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const onOpenChange = (next: boolean) => {
    if (remove.isPending) return
    setOpen(next)
    if (!next) remove.reset()
  }

  const onConfirm = () => {
    remove.mutate(undefined, {
      onSuccess: async () => {
        await navigate('/library', { replace: true })
        queryClient.removeQueries({ queryKey: sourceKeys.detail(source.id) })
      },
    })
  }

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogTrigger asChild>
        <Button variant="outline" className="h-11 shrink-0 sm:h-9">
          <Trash2 aria-hidden="true" />
          Delete
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this source?</AlertDialogTitle>
          <AlertDialogDescription>
            “{sourceTitle(source)}” and the concepts and questions that came only from it will be
            removed. This can't be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {remove.isError ? (
          <p role="alert" className="text-sm text-destructive">
            {requestErrorMessage(remove.error, "The source wasn't deleted. Please try again.")}
          </p>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={remove.isPending}>Cancel</AlertDialogCancel>
          <Button variant="destructive" onClick={onConfirm} disabled={remove.isPending}>
            {remove.isPending ? (
              <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
            ) : null}
            {remove.isPending ? 'Deleting…' : 'Delete source'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
