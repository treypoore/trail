import { ArrowRight, CheckCheck, ExternalLink, Layers } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'

import { AiBadge } from '@/components/AiBadge'
import { EmptyState } from '@/components/EmptyState'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { ApiError } from '@/lib/api'
import { useQueryClient } from '@tanstack/react-query'
import { cn } from '@/lib/utils'

import {
  reviewKeys,
  useDeleteCard,
  useSubmitReview,
  useUpdateCard,
  type CardPatch,
  type QueueItem,
  type Rating,
  type RatingName,
} from './api'
import { CardEditForm } from './CardEditForm'
import { CardMenu } from './CardMenu'
import { SourceTextSheet } from './SourceTextSheet'

const RATING_NAME: Record<Rating, RatingName> = { 1: 'again', 2: 'hard', 3: 'good', 4: 'easy' }

const RATINGS: { value: Rating; label: string }[] = [
  { value: 1, label: 'Again' },
  { value: 2, label: 'Hard' },
  { value: 3, label: 'Good' },
  { value: 4, label: 'Easy' },
]

interface Outcome {
  rating: Rating
  due: string
  intervalText: string
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return (
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) ||
    target.isContentEditable ||
    target.getAttribute('contenteditable') === 'true'
  )
}

/** A menu, dialog or sheet is open: shortcuts must not reach the card underneath. */
function overlayOpen(): boolean {
  return document.querySelector('[role="menu"], [role="dialog"], [role="alertdialog"]') !== null
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError && err.status !== 0 && err.status < 500
    ? fallback
    : `${fallback} Check your connection and try again.`
}

interface Props {
  initialItems: QueueItem[]
  nextDue: string | null
  filtered: boolean
  onReviewMore: () => void
}

/**
 * One review session over a snapshot of the queue.
 *
 * Rating is optimistic: the card advances immediately and the POST runs in the background. On
 * failure the outcome is removed, the card comes back revealed, and the next rating reuses the
 * same Idempotency-Key (one per card) so a request that actually landed is not double-counted.
 *
 * `duration_ms` is measured from when the card was presented to when it was rated.
 */
export function ReviewSession({ initialItems, nextDue, filtered, onReviewMore }: Props) {
  const qc = useQueryClient()
  const [items, setItems] = useState(initialItems)
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({})
  const [revealedFor, setRevealedFor] = useState<string | null>(null)
  const [rateError, setRateError] = useState<string | null>(null)
  const [editingFor, setEditingFor] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [cardErrorFor, setCardErrorFor] = useState<{ id: string; message: string } | null>(null)

  const submit = useSubmitReview()
  const updateCard = useUpdateCard()
  const deleteCard = useDeleteCard()

  const keys = useRef(new Map<string, string>())
  const inFlight = useRef(new Set<string>())
  const shownAt = useRef(0)
  const cardRef = useRef<HTMLDivElement>(null)

  const current = items.find((i) => !outcomes[i.card.id]) ?? null
  const currentId = current?.card.id ?? null
  const revealed = currentId !== null && revealedFor === currentId
  const editing = currentId !== null && editingFor === currentId
  const cardError = cardErrorFor && cardErrorFor.id === currentId ? cardErrorFor.message : null
  const setEditing = (on: boolean) => setEditingFor(on ? currentId : null)
  const setCardError = (message: string | null) =>
    setCardErrorFor(message && currentId ? { id: currentId, message } : null)

  // New card on screen: restart the timer, reset transient UI, and move focus to the card.
  useEffect(() => {
    shownAt.current = Date.now()
    cardRef.current?.focus({ preventScroll: true })
  }, [currentId])

  // Revealing moves focus to the card so Space/1-4 work and screen readers read the answer.
  useEffect(() => {
    if (revealed) cardRef.current?.focus({ preventScroll: true })
  }, [revealed])

  const reveal = useCallback(() => {
    if (currentId) setRevealedFor(currentId)
  }, [currentId])

  const rate = useCallback(
    (rating: Rating) => {
      if (!current || !revealed || editing) return
      const id = current.card.id
      if (inFlight.current.has(id)) return
      inFlight.current.add(id)

      let key = keys.current.get(id)
      if (!key) {
        key = crypto.randomUUID()
        keys.current.set(id, key)
      }
      const preview = current.preview[RATING_NAME[rating]]
      setRateError(null)
      setOutcomes((o) => ({
        ...o,
        [id]: { rating, due: preview.due, intervalText: preview.interval_text },
      }))

      submit
        .mutateAsync({
          cardId: id,
          rating,
          durationMs: Date.now() - shownAt.current,
          idempotencyKey: key,
        })
        .then((res) => {
          keys.current.delete(id)
          setOutcomes((o) =>
            o[id] ? { ...o, [id]: { ...o[id], due: res.due, intervalText: res.interval_text } } : o,
          )
          void qc.invalidateQueries({ queryKey: reviewKeys.stats() })
        })
        .catch((err: unknown) => {
          if (err instanceof ApiError && err.status === 409) {
            // The card was suspended elsewhere: drop it and move on.
            keys.current.delete(id)
            setOutcomes((o) => {
              const { [id]: _gone, ...rest } = o
              return rest
            })
            setItems((list) => list.filter((i) => i.card.id !== id))
            setRateError('That card was suspended, so it was skipped.')
            return
          }
          setOutcomes((o) => {
            const { [id]: _removed, ...rest } = o
            return rest
          })
          setRevealedFor(id)
          setRateError(errorMessage(err, "That rating didn't save."))
        })
        .finally(() => inFlight.current.delete(id))
    },
    [current, revealed, editing, submit, qc],
  )

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return
      if (isTypingTarget(e.target) || overlayOpen() || editing) return
      if (e.key === ' ') {
        // On a focused button/link, Space already means "activate it".
        if (e.target instanceof HTMLElement && e.target.closest('button, a, [role="button"]'))
          return
        if (current && !revealed) {
          e.preventDefault()
          reveal()
        }
        return
      }
      if (['1', '2', '3', '4'].includes(e.key) && revealed) {
        e.preventDefault()
        rate(Number(e.key) as Rating)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [current, revealed, editing, reveal, rate])

  function removeCard(id: string) {
    setItems((list) => list.filter((i) => i.card.id !== id))
  }

  function saveEdit(patch: CardPatch) {
    if (!current) return
    const id = current.card.id
    setCardError(null)
    updateCard.mutate(
      { id, patch },
      {
        onSuccess: (card) => {
          setItems((list) => list.map((i) => (i.card.id === id ? { ...i, card } : i)))
          setEditing(false)
        },
        onError: (err) => setCardError(errorMessage(err, "Couldn't save your changes.")),
      },
    )
  }

  function suspend() {
    if (!current) return
    const id = current.card.id
    setCardError(null)
    updateCard.mutate(
      { id, patch: { status: 'suspended' } },
      {
        onSuccess: () => removeCard(id),
        onError: (err) => setCardError(errorMessage(err, "Couldn't suspend this card.")),
      },
    )
  }

  function doDelete() {
    if (!current) return
    const id = current.card.id
    deleteCard.mutate(id, {
      onSuccess: () => {
        setConfirmDelete(false)
        removeCard(id)
      },
      onError: (err) => {
        setConfirmDelete(false)
        setCardError(errorMessage(err, "Couldn't delete this card."))
      },
    })
  }

  const done = Object.keys(outcomes).length
  const total = items.length

  if (!current) {
    if (done === 0) return <CaughtUp nextDue={nextDue} filtered={filtered} />
    return <Summary outcomes={Object.values(outcomes)} onReviewMore={onReviewMore} />
  }

  const { card, preview } = current
  const isNew = card.state === 'new'

  return (
    <div className="mx-auto grid max-w-2xl grid-cols-1 gap-4">
      <div className="grid grid-cols-1 gap-2">
        <div className="flex items-baseline justify-between text-sm text-muted-foreground">
          <span aria-live="polite">
            Card {Math.min(done + 1, total)} of {total}
          </span>
          {card.concept_name ? (
            <span className="min-w-0 truncate pl-3">{card.concept_name}</span>
          ) : null}
        </div>
        <div
          role="progressbar"
          aria-label="Session progress"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={done}
          className="h-1.5 overflow-hidden rounded-full bg-muted"
        >
          <div
            className="h-full rounded-full bg-primary motion-safe:transition-[width] motion-safe:duration-300"
            style={{ width: `${total ? (done / total) * 100 : 0}%` }}
          />
        </div>
      </div>

      <article
        ref={cardRef}
        tabIndex={-1}
        aria-label="Review card"
        className="rounded-xl border bg-card p-5 shadow-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:p-8"
      >
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            <AiBadge label="AI-generated" />
            {isNew ? <span className="font-medium text-foreground">New</span> : null}
            <Link
              to={`/library/${card.source_id}`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex max-w-full items-center gap-1 rounded-sm underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <span className="truncate">From {card.source_title ?? 'Untitled source'}</span>
              <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
              <span className="sr-only">(opens in a new tab)</span>
            </Link>
          </div>
          <CardMenu
            disabled={editing}
            onEdit={() => setEditing(true)}
            onSuspend={suspend}
            onDelete={() => setConfirmDelete(true)}
          />
        </div>

        {editing ? (
          <CardEditForm
            key={card.id}
            card={card}
            saving={updateCard.isPending}
            error={cardError}
            onSave={saveEdit}
            onCancel={() => {
              setEditing(false)
              setCardError(null)
            }}
          />
        ) : (
          <>
            <h2 className="text-xl leading-snug font-semibold [overflow-wrap:anywhere] sm:text-2xl">
              {card.front}
            </h2>
            <div aria-live="polite" className="mt-6 grid gap-4">
              {revealed ? (
                <>
                  <p className="border-t pt-5 text-lg leading-relaxed [overflow-wrap:anywhere]">
                    {card.back}
                  </p>
                  {card.explanation ? (
                    <p className="text-sm leading-relaxed [overflow-wrap:anywhere] text-muted-foreground">
                      {card.explanation}
                    </p>
                  ) : null}
                  <figure className="grid gap-1 rounded-lg bg-muted/50 p-3">
                    <blockquote className="border-l-2 border-primary/50 pl-3 text-sm leading-relaxed [overflow-wrap:anywhere] italic">
                      “{card.evidence_quote}”
                    </blockquote>
                    <figcaption className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                      <Link
                        to={`/library/${card.source_id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="rounded-sm text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
                      >
                        {card.source_title ?? 'Untitled source'}
                        <span className="sr-only"> (opens in a new tab)</span>
                      </Link>
                      <SourceTextSheet
                        sourceId={card.source_id}
                        chunkId={card.chunk_id}
                        quote={card.evidence_quote}
                        sourceTitle={card.source_title}
                      />
                    </figcaption>
                  </figure>
                </>
              ) : null}
            </div>
            {cardError ? (
              <p role="alert" className="mt-4 text-sm text-destructive">
                {cardError}
              </p>
            ) : null}
          </>
        )}
      </article>

      <div className="sticky bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-30 -mx-4 border-t bg-background/95 px-4 py-3 backdrop-blur sm:mx-0 sm:rounded-xl sm:border md:bottom-4">
        {rateError ? (
          <p role="alert" className="mb-2 text-sm text-destructive">
            {rateError} Rate the card again to retry.
          </p>
        ) : null}
        {revealed ? (
          <div
            role="group"
            aria-label="How well did you remember?"
            className="grid grid-cols-4 gap-2"
          >
            {RATINGS.map(({ value, label }) => (
              <Button
                key={value}
                type="button"
                variant={value === 3 ? 'default' : 'outline'}
                disabled={editing}
                onClick={() => rate(value)}
                aria-keyshortcuts={String(value)}
                className="h-16 flex-col gap-0.5 px-1 text-sm"
              >
                <span className="font-semibold">{label}</span>
                <span
                  className={cn('text-xs font-normal', value === 3 ? '' : 'text-muted-foreground')}
                >
                  {preview[RATING_NAME[value]].interval_text}
                </span>
                <span className="sr-only">
                  {' '}
                  next review in {preview[RATING_NAME[value]].interval_text}
                </span>
              </Button>
            ))}
          </div>
        ) : (
          <Button
            type="button"
            className="h-12 w-full text-base"
            disabled={editing}
            onClick={reveal}
            aria-keyshortcuts="Space"
          >
            Show answer
            <kbd className="hidden rounded border border-primary-foreground/40 px-1.5 text-xs font-normal sm:inline">
              Space
            </kbd>
          </Button>
        )}
        <p className="mt-2 hidden text-center text-xs text-muted-foreground sm:block">
          Space shows the answer. Keys 1 to 4 rate it. You decide how well you remembered.
        </p>
      </div>

      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this card?</AlertDialogTitle>
            <AlertDialogDescription>
              It will be removed from your reviews for good. Your source stays untouched.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault()
                doDelete()
              }}
              disabled={deleteCard.isPending}
            >
              Delete card
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function CaughtUp({ nextDue, filtered }: { nextDue: string | null; filtered: boolean }) {
  const next = nextDue ? new Date(nextDue) : null
  const nextText = next && !Number.isNaN(next.getTime()) ? formatNextDue(next) : null
  return (
    <EmptyState
      icon={CheckCheck}
      title="All caught up"
      description={
        nextText
          ? `Next card due ${nextText}.`
          : filtered
            ? 'Nothing is due for this filter right now.'
            : 'Nothing is due right now. New cards appear as you add sources.'
      }
      action={
        <div className="flex flex-wrap justify-center gap-2">
          <Button asChild>
            <Link to="/">Back to Today</Link>
          </Button>
          {filtered ? (
            <Button asChild variant="outline">
              <Link to="/review">Review everything</Link>
            </Button>
          ) : (
            <Button asChild variant="outline">
              <Link to="/library">Add a source</Link>
            </Button>
          )}
        </div>
      }
    />
  )
}

function formatNextDue(d: Date): string {
  const mins = Math.round((d.getTime() - Date.now()) / 60_000)
  if (mins <= 1) return 'now'
  if (mins < 60) return `in ${mins} min`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `in ${hours} h`
  return `in ${Math.round(hours / 24)} d`
}

function Summary({ outcomes, onReviewMore }: { outcomes: Outcome[]; onReviewMore: () => void }) {
  const counts = useMemo(() => {
    const c: Record<Rating, number> = { 1: 0, 2: 0, 3: 0, 4: 0 }
    for (const o of outcomes) c[o.rating] += 1
    return c
  }, [outcomes])
  const total = outcomes.length
  // Recalled = anything but Again.
  const recallPct = Math.round(((total - counts[1]) / total) * 100)
  const nextDue = outcomes.map((o) => o.due).sort()[0]
  const nextOutcome = outcomes.find((o) => o.due === nextDue)

  return (
    <section aria-labelledby="summary-heading" className="mx-auto grid max-w-2xl gap-6">
      <div className="rounded-xl border bg-card p-6 text-center shadow-xs sm:p-8">
        <span className="mx-auto mb-4 grid size-11 place-items-center rounded-full bg-accent text-accent-foreground">
          <Layers className="size-5" aria-hidden="true" />
        </span>
        <h2 id="summary-heading" className="text-xl font-semibold">
          Session complete
        </h2>
        <p className="mt-1 text-muted-foreground" role="status">
          You reviewed {total} {total === 1 ? 'card' : 'cards'} and recalled {recallPct}%.
        </p>
        <dl className="mt-6 grid grid-cols-4 gap-2 text-center">
          {RATINGS.map(({ value, label }) => (
            <div key={value} className="rounded-lg bg-muted/50 p-3">
              <dd className="text-2xl font-semibold tabular-nums">{counts[value]}</dd>
              <dt className="text-xs text-muted-foreground">{label}</dt>
            </div>
          ))}
        </dl>
        {nextOutcome ? (
          <p className="mt-6 text-sm text-muted-foreground">
            Next card due {formatNextDue(new Date(nextOutcome.due))}.
          </p>
        ) : null}
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:justify-center">
        <Button asChild className="h-11 sm:h-10">
          <Link to="/">
            Back to Today <ArrowRight aria-hidden="true" />
          </Link>
        </Button>
        <Button variant="outline" className="h-11 sm:h-10" onClick={onReviewMore}>
          Review more
        </Button>
      </div>
    </section>
  )
}
