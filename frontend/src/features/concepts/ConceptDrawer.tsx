import { FileQuestion, Loader2, MessagesSquare, Pencil, Search, Trash2 } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { AiBadge } from '@/components/AiBadge'
import { ErrorState } from '@/components/ErrorState'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useChunk } from '@/features/sources/api'
import { useDebouncedValue } from '@/features/sources/useDebouncedValue'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

import {
  conceptErrorMessage,
  useConcept,
  useConcepts,
  useDeleteConcept,
  useMergeConcept,
  useUpdateConcept,
  type ConceptDetail,
  type ConceptMention,
} from './api'
import { importanceLabel, useConceptParam } from './param'
import { splitAtQuote } from './highlight'

export const MAX_NAME_CHARS = 200
export const MAX_DEFINITION_CHARS = 2000

/** Mount once per page that can show concepts; it opens whenever `?concept=<id>` is present. */
export function ConceptDrawer() {
  const { id, close } = useConceptParam()
  return (
    <Sheet open={Boolean(id)} onOpenChange={(next) => !next && close()}>
      <SheetContent className="w-full gap-0 overflow-y-auto sm:max-w-lg">
        {id ? <DrawerBody key={id} id={id} /> : null}
      </SheetContent>
    </Sheet>
  )
}

function DrawerHeader({ title, description }: { title: string; description?: string }) {
  return (
    <SheetHeader className="pr-12">
      <SheetTitle className="text-xl break-words">{title}</SheetTitle>
      <SheetDescription className={description ? undefined : 'sr-only'}>
        {description ?? 'Concept details'}
      </SheetDescription>
    </SheetHeader>
  )
}

function DrawerBody({ id }: { id: string }) {
  const concept = useConcept(id)

  if (concept.isPending) {
    return (
      <>
        <DrawerHeader title="Loading concept" />
        <div role="status" aria-busy="true" aria-label="Loading concept" className="grid gap-4 p-4">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      </>
    )
  }
  if (concept.isError) {
    if (concept.error instanceof ApiError && concept.error.status === 404) {
      return (
        <>
          <DrawerHeader title="Concept not found" />
          <div className="flex flex-col items-center gap-2 p-6 text-center" role="status">
            <FileQuestion className="size-6 text-muted-foreground" aria-hidden="true" />
            <p className="font-medium">This concept no longer exists</p>
            <p className="text-sm text-muted-foreground">
              It was deleted or merged into another concept.
            </p>
          </div>
        </>
      )
    }
    return (
      <>
        <DrawerHeader title="Concept" />
        <div className="p-4">
          <ErrorState
            title="Couldn't load this concept"
            description="Something went wrong on our side or your connection dropped."
            onRetry={() => void concept.refetch()}
            retrying={concept.isFetching}
          />
        </div>
      </>
    )
  }
  return <ConceptView concept={concept.data} />
}

function ConceptView({ concept }: { concept: ConceptDetail }) {
  const { open, close } = useConceptParam()
  const sourceLabel = `${concept.source_count} ${concept.source_count === 1 ? 'source' : 'sources'}`
  return (
    <>
      <DrawerHeader
        title={concept.name}
        description={`${importanceLabel(concept.importance)} · ${sourceLabel}`}
      />
      <div className="grid gap-6 p-4 pt-0 pb-8">
        <RenameForm concept={concept} />
        <div>
          <Button asChild variant="outline" size="sm">
            <Link to={`/tutor?scope=concept:${concept.id}`}>
              <MessagesSquare aria-hidden="true" />
              Ask tutor about this
            </Link>
          </Button>
        </div>

        <section aria-labelledby="concept-definition" className="grid gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h3 id="concept-definition" className="text-sm font-semibold">
              Definition
            </h3>
            {concept.user_edited ? <Badge variant="secondary">Edited by you</Badge> : <AiBadge />}
          </div>
          <DefinitionForm concept={concept} />
          {concept.definition_chunk ? (
            <p className="text-xs text-muted-foreground">
              From{' '}
              <Link
                to={`/library/${concept.definition_chunk.source_id}`}
                className="text-primary underline-offset-4 hover:underline"
              >
                {concept.definition_chunk.source_title ?? 'Untitled source'}
              </Link>
            </p>
          ) : null}
        </section>

        <section aria-labelledby="concept-evidence" className="grid gap-3">
          <h3 id="concept-evidence" className="text-sm font-semibold">
            Evidence from your sources
          </h3>
          {concept.mentions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No quotes were saved for this concept.</p>
          ) : (
            <ul className="grid gap-3">
              {concept.mentions.map((m) => (
                <li key={`${m.chunk_id}:${m.evidence_quote}`}>
                  <Evidence mention={m} />
                </li>
              ))}
            </ul>
          )}
        </section>

        <Separator />
        <MergeSection concept={concept} onMerged={(intoId) => open(intoId, true)} />
        <DeleteSection concept={concept} onDeleted={close} />
      </div>
    </>
  )
}

function Evidence({ mention }: { mention: ConceptMention }) {
  const [shown, setShown] = useState(false)
  const chunk = useChunk(mention.source_id, mention.chunk_id, shown)
  const split = chunk.data ? splitAtQuote(chunk.data.text, mention.evidence_quote) : null

  return (
    <figure className="grid gap-2 rounded-lg border bg-card p-3">
      <blockquote className="border-l-2 border-primary/50 pl-3 text-sm leading-relaxed">
        “{mention.evidence_quote}”
      </blockquote>
      <figcaption className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <Link
          to={`/library/${mention.source_id}`}
          className="text-primary underline-offset-4 hover:underline"
        >
          {mention.source_title ?? 'Untitled source'}
        </Link>
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={shown}
          onClick={() => setShown((v) => !v)}
          className="h-8"
        >
          {shown ? 'Hide source text' : 'Show in source'}
        </Button>
      </figcaption>
      {shown ? (
        <div aria-live="polite">
          {chunk.isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : chunk.isError ? (
            <p role="alert" className="text-sm text-destructive">
              Couldn't load the source text.{' '}
              <button
                type="button"
                className="underline underline-offset-4"
                onClick={() => void chunk.refetch()}
              >
                Try again
              </button>
            </p>
          ) : (
            <p
              tabIndex={0}
              className="max-h-64 overflow-y-auto rounded-md bg-muted/50 p-3 text-sm leading-relaxed whitespace-pre-wrap focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              {split ? (
                <>
                  {split.before}
                  <mark className="rounded-sm bg-emerald-200 px-0.5 text-foreground">
                    {split.match}
                  </mark>
                  {split.after}
                </>
              ) : (
                chunk.data.text
              )}
            </p>
          )}
        </div>
      ) : null}
    </figure>
  )
}

function RenameForm({ concept }: { concept: ConceptDetail }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(concept.name)
  const [error, setError] = useState<string | null>(null)
  const update = useUpdateConcept(concept.id)
  const inputId = useId()
  const errorId = useId()
  const editBtn = useRef<HTMLButtonElement>(null)

  const cancel = () => {
    setEditing(false)
    setError(null)
    update.reset()
    requestAnimationFrame(() => editBtn.current?.focus())
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    const next = name.trim()
    if (!next) return setError('Give the concept a name.')
    if (next.length > MAX_NAME_CHARS) {
      return setError(`Keep the name under ${MAX_NAME_CHARS} characters.`)
    }
    if (next === concept.name) return cancel()
    setError(null)
    update.mutate(
      { name: next },
      {
        onSuccess: () => {
          setEditing(false)
          requestAnimationFrame(() => editBtn.current?.focus())
        },
        onError: (err) =>
          setError(conceptErrorMessage(err, "The name wasn't saved. Please try again.")),
      },
    )
  }

  if (!editing) {
    return (
      <div>
        <Button
          ref={editBtn}
          variant="outline"
          size="sm"
          onClick={() => {
            setName(concept.name)
            setEditing(true)
          }}
        >
          <Pencil aria-hidden="true" />
          Rename
        </Button>
      </div>
    )
  }
  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-2">
      <Label htmlFor={inputId}>Concept name</Label>
      <Input
        id={inputId}
        value={name}
        autoFocus
        onChange={(e) => setName(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className="h-11 sm:h-9"
      />
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={update.isPending} className="h-11 sm:h-9">
          {update.isPending ? (
            <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
          ) : null}
          Save name
        </Button>
        <Button type="button" variant="outline" onClick={cancel} className="h-11 sm:h-9">
          Cancel
        </Button>
      </div>
    </form>
  )
}

function DefinitionForm({ concept }: { concept: ConceptDetail }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(concept.definition)
  const [error, setError] = useState<string | null>(null)
  const update = useUpdateConcept(concept.id)
  const textId = useId()
  const errorId = useId()
  const editBtn = useRef<HTMLButtonElement>(null)

  const cancel = () => {
    setEditing(false)
    setError(null)
    update.reset()
    requestAnimationFrame(() => editBtn.current?.focus())
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    const next = text.trim()
    if (!next) return setError('Write a definition.')
    if (next.length > MAX_DEFINITION_CHARS) {
      return setError(`Keep the definition under ${MAX_DEFINITION_CHARS} characters.`)
    }
    if (next === concept.definition) return cancel()
    setError(null)
    update.mutate(
      { definition: next },
      {
        onSuccess: () => {
          setEditing(false)
          requestAnimationFrame(() => editBtn.current?.focus())
        },
        onError: (err) =>
          setError(conceptErrorMessage(err, "The definition wasn't saved. Please try again.")),
      },
    )
  }

  if (!editing) {
    return (
      <div className="grid gap-2">
        <p className="text-sm leading-relaxed whitespace-pre-wrap">{concept.definition}</p>
        <div>
          <Button
            ref={editBtn}
            variant="outline"
            size="sm"
            onClick={() => {
              setText(concept.definition)
              setEditing(true)
            }}
          >
            <Pencil aria-hidden="true" />
            Edit definition
          </Button>
        </div>
      </div>
    )
  }
  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-2">
      <Label htmlFor={textId} className="sr-only">
        Definition
      </Label>
      <Textarea
        id={textId}
        value={text}
        autoFocus
        onChange={(e) => setText(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className={cn('h-36 field-sizing-fixed resize-y bg-background')}
      />
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={update.isPending} className="h-11 sm:h-9">
          {update.isPending ? (
            <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
          ) : null}
          Save definition
        </Button>
        <Button type="button" variant="outline" onClick={cancel} className="h-11 sm:h-9">
          Cancel
        </Button>
      </div>
    </form>
  )
}

function MergeSection({
  concept,
  onMerged,
}: {
  concept: ConceptDetail
  onMerged: (intoId: string) => void
}) {
  const [search, setSearch] = useState('')
  const q = useDebouncedValue(search.trim(), 250)
  const results = useConcepts({ q, sort: 'importance', limit: 8 })
  const [target, setTarget] = useState<{ id: string; name: string } | null>(null)
  const merge = useMergeConcept(concept.id)
  const searchId = useId()
  const [done, setDone] = useState(false)

  useEffect(() => {
    if (!target) merge.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target])

  const options = (results.data?.items ?? []).filter((c) => c.id !== concept.id)

  const onConfirm = () => {
    if (!target) return
    const intoId = target.id
    merge.mutate(intoId, {
      onSuccess: () => {
        setDone(true)
        setTarget(null)
        onMerged(intoId)
      },
    })
  }

  return (
    <section aria-labelledby="concept-merge" className="grid gap-2">
      <h3 id="concept-merge" className="text-sm font-semibold">
        Merge into another concept
      </h3>
      <p className="text-sm text-muted-foreground">
        Use this when two concepts are really the same idea. Their evidence is combined.
      </p>
      <Label htmlFor={searchId} className="sr-only">
        Search your concepts
      </Label>
      <div className="relative">
        <Search
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
        <Input
          id={searchId}
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search your concepts…"
          className="h-11 pl-9 sm:h-9"
        />
      </div>
      <div aria-live="polite">
        {results.isError ? (
          <p role="alert" className="text-sm text-destructive">
            Couldn't load your concepts.{' '}
            <button
              type="button"
              className="underline underline-offset-4"
              onClick={() => void results.refetch()}
            >
              Try again
            </button>
          </p>
        ) : results.isPending ? (
          <Skeleton className="h-10 w-full" />
        ) : options.length === 0 ? (
          <p className="text-sm text-muted-foreground">No other concepts match.</p>
        ) : (
          <ul aria-label="Merge targets" className="grid gap-1">
            {options.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => setTarget({ id: c.id, name: c.name })}
                  className="flex min-h-11 w-full items-center rounded-md border px-3 text-left text-sm hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none sm:min-h-9"
                >
                  {c.name}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {done ? (
        <p className="sr-only" role="status">
          Concepts merged.
        </p>
      ) : null}
      <AlertDialog
        open={target !== null}
        onOpenChange={(o) => !o && !merge.isPending && setTarget(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Merge these concepts?</AlertDialogTitle>
            <AlertDialogDescription>
              “{concept.name}” will be merged into “{target?.name}”. Its evidence moves over and “
              {concept.name}” goes away. This can't be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {merge.isError ? (
            <p role="alert" className="text-sm text-destructive">
              {conceptErrorMessage(merge.error, "The concepts weren't merged. Please try again.")}
            </p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={merge.isPending}>Cancel</AlertDialogCancel>
            <Button onClick={onConfirm} disabled={merge.isPending}>
              {merge.isPending ? (
                <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
              ) : null}
              {merge.isPending ? 'Merging…' : 'Merge concepts'}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}

function DeleteSection({ concept, onDeleted }: { concept: ConceptDetail; onDeleted: () => void }) {
  const [open, setOpen] = useState(false)
  const remove = useDeleteConcept(concept.id)

  return (
    <section aria-label="Delete concept">
      <Button
        variant="outline"
        className="h-11 sm:h-9"
        onClick={() => {
          remove.reset()
          setOpen(true)
        }}
      >
        <Trash2 aria-hidden="true" />
        Delete concept
      </Button>
      <AlertDialog open={open} onOpenChange={(o) => !remove.isPending && setOpen(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this concept?</AlertDialogTitle>
            <AlertDialogDescription>
              “{concept.name}” and its definition will be removed. Your sources stay as they are.
              This can't be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {remove.isError ? (
            <p role="alert" className="text-sm text-destructive">
              {conceptErrorMessage(remove.error, "The concept wasn't deleted. Please try again.")}
            </p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={remove.isPending}>Cancel</AlertDialogCancel>
            <Button
              variant="destructive"
              disabled={remove.isPending}
              onClick={() =>
                remove.mutate(undefined, {
                  onSuccess: () => {
                    setOpen(false)
                    onDeleted()
                  },
                })
              }
            >
              {remove.isPending ? (
                <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
              ) : null}
              {remove.isPending ? 'Deleting…' : 'Delete concept'}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  )
}
