import { Library, Loader2, Plus, Search, SearchX } from 'lucide-react'
import { useId, useState } from 'react'

import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { AddSourceDialog } from '@/features/sources/AddSourceDialog'
import { useSourcesInfinite } from '@/features/sources/api'
import { SourceList, SourceListSkeleton } from '@/features/sources/SourceList'
import type { SourceStatus } from '@/features/sources/types'
import { useDebouncedValue } from '@/features/sources/useDebouncedValue'

const STATUS_FILTERS: { value: '' | SourceStatus; label: string }[] = [
  { value: '', label: 'All statuses' },
  { value: 'ready', label: 'Ready' },
  { value: 'needs_input', label: 'Needs your input' },
  { value: 'failed', label: 'Failed' },
  { value: 'queued', label: 'Queued' },
]

export function LibraryPage() {
  const [status, setStatus] = useState<'' | SourceStatus>('')
  const [search, setSearch] = useState('')
  const q = useDebouncedValue(search.trim(), 300)
  const filtered = Boolean(status || q)
  const sources = useSourcesInfinite({
    ...(status ? { status } : {}),
    ...(q ? { q } : {}),
  })
  const searchId = useId()
  const statusId = useId()

  const items = sources.data?.pages.flatMap((p) => p.items) ?? []

  let body
  if (sources.isPending) {
    body = <SourceListSkeleton />
  } else if (sources.isError) {
    body = (
      <ErrorState
        title="Couldn't load your library"
        description="Something went wrong on our side or your connection dropped. Your sources are safe."
        onRetry={() => void sources.refetch()}
        retrying={sources.isFetching}
      />
    )
  } else if (items.length === 0 && filtered) {
    body = (
      <EmptyState
        icon={SearchX}
        title="No sources match"
        description="Try a different search or status."
        action={
          <Button
            variant="outline"
            onClick={() => {
              setSearch('')
              setStatus('')
            }}
          >
            Clear filters
          </Button>
        }
      />
    )
  } else if (items.length === 0) {
    body = (
      <EmptyState
        icon={Library}
        title="Your library is empty"
        description="Paste a link, your notes or a transcript. Trail turns it into concepts and review questions in the background."
        action={
          <AddSourceDialog
            trigger={
              <Button className="h-11 sm:h-9">
                <Plus aria-hidden="true" />
                Add your first source
              </Button>
            }
          />
        }
      />
    )
  } else {
    body = (
      <div className="grid gap-4">
        <SourceList sources={items} label="Sources" />
        {sources.hasNextPage ? (
          <Button
            variant="outline"
            className="justify-self-center"
            onClick={() => void sources.fetchNextPage()}
            disabled={sources.isFetchingNextPage}
          >
            {sources.isFetchingNextPage ? (
              <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
            ) : null}
            {sources.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        ) : null}
      </div>
    )
  }

  return (
    <>
      <PageHeader
        title="Library"
        description="Everything you've saved, in one place."
        actions={<AddSourceDialog />}
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-[1fr_14rem]">
        <div className="grid gap-1.5">
          <Label htmlFor={searchId} className="sr-only">
            Search by title
          </Label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              id={searchId}
              type="search"
              placeholder="Search by title"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-11 pl-9 sm:h-9"
            />
          </div>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor={statusId} className="sr-only">
            Filter by status
          </Label>
          <NativeSelect
            id={statusId}
            value={status}
            onChange={(e) => setStatus(e.target.value as '' | SourceStatus)}
            className="h-11 sm:h-9"
          >
            {STATUS_FILTERS.map((f) => (
              <NativeSelectOption key={f.value} value={f.value}>
                {f.label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      </div>
      {body}
    </>
  )
}
