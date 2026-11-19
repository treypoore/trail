import { Lightbulb, Loader2, Search, SearchX } from 'lucide-react'
import { useId, useState } from 'react'

import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Skeleton } from '@/components/ui/skeleton'
import { useDebouncedValue } from '@/features/sources/useDebouncedValue'

import { useConceptsInfinite, type Mastery } from './api'
import { ConceptChip } from './ConceptChips'
import { ConceptDrawer } from './ConceptDrawer'
import { useConceptParam } from './param'

const MASTERY_LABELS: Record<Mastery, string> = {
  not_started: 'Not started',
  learning: 'Learning',
  reviewing: 'Reviewing',
  mastered: 'Mastered',
}

export function ConceptsPage() {
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<'importance' | 'mastery' | 'recent'>('importance')
  const q = useDebouncedValue(search.trim(), 300)
  const concepts = useConceptsInfinite({ sort, ...(q ? { q } : {}) })
  const { open } = useConceptParam()
  const searchId = useId()
  const sortId = useId()
  const items = concepts.data?.pages.flatMap((p) => p.items) ?? []

  let body
  if (concepts.isPending) {
    body = (
      <div role="status" aria-busy="true" aria-label="Loading concepts" className="grid gap-3">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-20 w-full" />
        ))}
      </div>
    )
  } else if (concepts.isError) {
    body = (
      <ErrorState
        title="Couldn't load your concepts"
        description="Something went wrong on our side or your connection dropped."
        onRetry={() => void concepts.refetch()}
        retrying={concepts.isFetching}
      />
    )
  } else if (items.length === 0 && q) {
    body = (
      <EmptyState
        icon={SearchX}
        title="No concepts match"
        description="Try a different search."
        action={
          <Button variant="outline" onClick={() => setSearch('')}>
            Clear search
          </Button>
        }
      />
    )
  } else if (items.length === 0) {
    body = (
      <EmptyState
        icon={Lightbulb}
        title="No concepts yet"
        description="Add a source and Trail will pull out its key ideas."
      />
    )
  } else {
    body = (
      <>
        <ul className="grid gap-3 md:grid-cols-2" aria-label="Concepts">
          {items.map((c) => (
            <li key={c.id} className="grid gap-2 rounded-xl border bg-card p-4">
              <div>
                <ConceptChip concept={c} onOpen={(id) => open(id)} />
              </div>
              <p className="line-clamp-2 text-sm text-muted-foreground">{c.definition}</p>
              <p className="text-xs text-muted-foreground">
                {c.source_count} {c.source_count === 1 ? 'source' : 'sources'}
                {c.mastery !== 'not_started' ? ` · ${MASTERY_LABELS[c.mastery]}` : ''}
              </p>
            </li>
          ))}
        </ul>
        {concepts.hasNextPage ? (
          <div className="flex justify-center">
            <Button
              variant="outline"
              className="h-11 sm:h-9"
              disabled={concepts.isFetchingNextPage}
              onClick={() => void concepts.fetchNextPage()}
            >
              {concepts.isFetchingNextPage ? (
                <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
              ) : null}
              {concepts.isFetchingNextPage ? 'Loading…' : 'Load more'}
            </Button>
          </div>
        ) : null}
      </>
    )
  }

  return (
    <div className="grid gap-6">
      <PageHeader title="Concepts" description="The ideas Trail found across your sources." />
      <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
        <div className="grid gap-1.5">
          <Label htmlFor={searchId}>Search concepts</Label>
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
              placeholder="Search by name…"
              className="h-11 pl-9 sm:h-9"
            />
          </div>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor={sortId}>Sort by</Label>
          <NativeSelect
            id={sortId}
            value={sort}
            onChange={(e) => setSort(e.target.value as 'importance' | 'mastery' | 'recent')}
            className="h-11 sm:h-9"
          >
            <NativeSelectOption value="importance">Importance</NativeSelectOption>
            <NativeSelectOption value="mastery">Mastery</NativeSelectOption>
            <NativeSelectOption value="recent">Recently added</NativeSelectOption>
          </NativeSelect>
        </div>
      </div>
      <div aria-live="polite">{body}</div>
      <ConceptDrawer />
    </div>
  )
}
