import { Lightbulb } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

import { useConcepts, type ConceptSummary } from './api'
import { importanceLabel, useConceptParam } from './param'

/** Dot size and fill both encode importance; the text label is in the accessible name. */
export function ImportanceDot({ importance }: { importance: number }) {
  return (
    <span
      aria-hidden="true"
      data-importance={importance}
      className={cn(
        'shrink-0 rounded-full',
        importance >= 4 && 'size-2.5 bg-primary',
        importance === 3 && 'size-2 bg-primary/60',
        importance <= 2 && 'size-1.5 bg-muted-foreground/60',
      )}
    />
  )
}

export function ConceptChip({
  concept,
  onOpen,
}: {
  concept: ConceptSummary
  onOpen: (id: string) => void
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(concept.id)}
      className="inline-flex min-h-11 max-w-full items-center gap-2 rounded-full border bg-card px-3.5 py-1.5 text-sm hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none sm:min-h-9"
    >
      <ImportanceDot importance={concept.importance} />
      <span className="truncate">{concept.name}</span>
      <span className="sr-only">, importance {importanceLabel(concept.importance)}</span>
    </button>
  )
}

/** The Concepts section on a ready source's detail page. */
export function SourceConcepts({ sourceId }: { sourceId: string }) {
  const concepts = useConcepts({ source_id: sourceId, sort: 'importance', limit: 100 })
  const { open } = useConceptParam()

  let body
  if (concepts.isPending) {
    body = (
      <div
        role="status"
        aria-busy="true"
        aria-label="Loading concepts"
        className="flex flex-wrap gap-2"
      >
        {[28, 36, 24, 32, 20].map((w) => (
          <Skeleton key={w} className="h-9 rounded-full" style={{ width: `${w * 4}px` }} />
        ))}
      </div>
    )
  } else if (concepts.isError) {
    body = (
      <ErrorState
        title="Couldn't load concepts"
        description="Something went wrong on our side or your connection dropped."
        onRetry={() => void concepts.refetch()}
        retrying={concepts.isFetching}
      />
    )
  } else if (concepts.data.items.length === 0) {
    body = (
      <EmptyState
        icon={Lightbulb}
        title="No concepts found in this source"
        description="It may be too short or too thin to pull ideas from. Try adding a longer text."
      />
    )
  } else {
    body = (
      <ul className="flex flex-wrap gap-2" aria-label="Concepts in this source">
        {concepts.data.items.map((c) => (
          <li key={c.id} className="max-w-full">
            <ConceptChip concept={c} onOpen={(id) => open(id)} />
          </li>
        ))}
      </ul>
    )
  }

  return (
    <section aria-labelledby="source-concepts" className="grid gap-3">
      <h2 id="source-concepts" className="text-base font-semibold">
        Key concepts
      </h2>
      {body}
    </section>
  )
}
