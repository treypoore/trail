import { Loader2, MessagesSquare } from 'lucide-react'
import { useId, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Skeleton } from '@/components/ui/skeleton'
import { useConcepts } from '@/features/concepts/api'
import { useSources } from '@/features/sources/api'
import { useDebouncedValue } from '@/features/sources/useDebouncedValue'

import { useCreateThread, useThreads } from './api'
import { parseScope, scopeKind } from './scope'
import { ConceptScope, SourceScope } from './ThreadPage'
import type { TutorScope } from './types'

function NewChat({ initial }: { initial: TutorScope }) {
  const [scope, setScope] = useState<TutorScope>(initial)
  const [conceptSearch, setConceptSearch] = useState('')
  const q = useDebouncedValue(conceptSearch.trim(), 250)
  const create = useCreateThread()
  const navigate = useNavigate()
  const typeId = useId()
  const pickId = useId()
  const searchId = useId()

  const sources = useSources({ status: 'ready', limit: 100 })
  const concepts = useConcepts({ ...(q ? { q } : {}), limit: 20 }, scope.type === 'concept')

  const start = () =>
    create.mutate(scope, { onSuccess: (thread) => void navigate(`/tutor/${thread.id}`) })

  const sourceItems = sources.data?.items ?? []
  const conceptItems = concepts.data?.items ?? []
  const needsPick = scope.type !== 'all' && !scope.id

  return (
    <section aria-labelledby="new-chat" className="grid gap-4 rounded-xl border bg-card p-4 sm:p-5">
      <h2 id="new-chat" className="text-base font-semibold">
        New chat
      </h2>
      <div className="grid gap-2">
        <Label htmlFor={typeId}>Ask about</Label>
        <NativeSelect
          id={typeId}
          value={scope.type}
          onChange={(event) => {
            const type = event.target.value
            setScope(type === 'all' ? { type: 'all' } : ({ type, id: '' } as TutorScope))
          }}
        >
          <NativeSelectOption value="all">All my sources</NativeSelectOption>
          <NativeSelectOption value="source">One source</NativeSelectOption>
          <NativeSelectOption value="concept">One concept</NativeSelectOption>
        </NativeSelect>
      </div>

      {scope.type === 'source' ? (
        <div className="grid gap-2">
          <Label htmlFor={pickId}>Source</Label>
          <NativeSelect
            id={pickId}
            value={scope.id}
            onChange={(event) => setScope({ type: 'source', id: event.target.value })}
          >
            <NativeSelectOption value="">Choose a source…</NativeSelectOption>
            {scope.id && !sourceItems.some((s) => s.id === scope.id) ? (
              <NativeSelectOption value={scope.id}>Selected source</NativeSelectOption>
            ) : null}
            {sourceItems.map((s) => (
              <NativeSelectOption key={s.id} value={s.id}>
                {s.title ?? 'Untitled'}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {scope.id ? (
            <p className="text-xs text-muted-foreground">
              <SourceScope id={scope.id} />
            </p>
          ) : null}
        </div>
      ) : null}

      {scope.type === 'concept' ? (
        <div className="grid gap-2">
          <Label htmlFor={searchId}>Find a concept</Label>
          <Input
            id={searchId}
            type="search"
            value={conceptSearch}
            onChange={(event) => setConceptSearch(event.target.value)}
            placeholder="Search your concepts"
          />
          <Label htmlFor={pickId} className="sr-only">
            Concept
          </Label>
          <NativeSelect
            id={pickId}
            value={scope.id}
            onChange={(event) => setScope({ type: 'concept', id: event.target.value })}
          >
            <NativeSelectOption value="">Choose a concept…</NativeSelectOption>
            {scope.id && !conceptItems.some((c) => c.id === scope.id) ? (
              <NativeSelectOption value={scope.id}>Selected concept</NativeSelectOption>
            ) : null}
            {conceptItems.map((c) => (
              <NativeSelectOption key={c.id} value={c.id}>
                {c.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {scope.id ? (
            <p className="text-xs text-muted-foreground">
              <ConceptScope id={scope.id} />
            </p>
          ) : null}
        </div>
      ) : null}

      {create.isError ? (
        <p role="alert" className="text-sm text-destructive">
          Couldn't start the chat. Check that the source or concept still exists and try again.
        </p>
      ) : null}
      <div>
        <Button onClick={start} disabled={create.isPending || needsPick}>
          {create.isPending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Start chat
        </Button>
      </div>
    </section>
  )
}

export function TutorPage() {
  const [params] = useSearchParams()
  const initial = parseScope(params.get('scope'))
  const threads = useThreads()

  let list
  if (threads.isPending) {
    list = (
      <div role="status" aria-busy="true" aria-label="Loading conversations" className="grid gap-2">
        <Skeleton className="h-14 w-full" />
        <Skeleton className="h-14 w-full" />
      </div>
    )
  } else if (threads.isError) {
    list = (
      <ErrorState
        title="Couldn't load your conversations"
        description="Something went wrong on our side or your connection dropped."
        onRetry={() => void threads.refetch()}
        retrying={threads.isFetching}
      />
    )
  } else if (threads.data.length === 0) {
    list = (
      <EmptyState
        icon={MessagesSquare}
        title="No conversations yet"
        description="Start a chat above. Every answer cites where it came from in your sources."
      />
    )
  } else {
    list = (
      <ul className="grid gap-2">
        {threads.data.map((t) => (
          <li key={t.id}>
            <Link
              to={`/tutor/${t.id}`}
              className="block rounded-lg border bg-card px-4 py-3 hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <span className="block font-medium [overflow-wrap:anywhere]">
                {t.title ?? 'New conversation'}
              </span>
              <span className="text-xs text-muted-foreground">
                {scopeKind(t.scope)} · {new Date(t.created_at).toLocaleDateString()}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    )
  }

  return (
    <>
      <PageHeader
        title="Tutor"
        description="Ask questions answered only from your own sources, with citations."
      />
      <div className="grid gap-8 md:max-w-2xl">
        <NewChat key={params.get('scope') ?? 'all'} initial={initial} />
        <section aria-labelledby="past-chats" className="grid gap-3">
          <h2 id="past-chats" className="text-base font-semibold">
            Your conversations
          </h2>
          {list}
        </section>
      </div>
    </>
  )
}
