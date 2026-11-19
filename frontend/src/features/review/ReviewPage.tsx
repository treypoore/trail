import { useSearchParams } from 'react-router'

import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Skeleton } from '@/components/ui/skeleton'

import { useReviewQueue, useReviewStats } from './api'
import { ReviewSession } from './ReviewSession'

export function ReviewPage() {
  const [params] = useSearchParams()
  const conceptId = params.get('concept_id')
  const sourceId = params.get('source_id')
  const queue = useReviewQueue({ limit: 20, concept_id: conceptId, source_id: sourceId })
  const stats = useReviewStats()

  let body
  if (queue.isPending) {
    body = (
      <div
        role="status"
        aria-busy="true"
        aria-label="Loading your review queue"
        className="mx-auto grid max-w-2xl gap-4"
      >
        <Skeleton className="h-2 w-full" />
        <Skeleton className="h-56 w-full rounded-xl" />
        <Skeleton className="h-12 w-full" />
      </div>
    )
  } else if (queue.isError) {
    body = (
      <div className="mx-auto max-w-2xl">
        <ErrorState
          title="Couldn't load your reviews"
          description="Check your connection and try again."
          onRetry={() => void queue.refetch()}
          retrying={queue.isFetching}
        />
      </div>
    )
  } else {
    body = (
      <ReviewSession
        // A fresh snapshot (initial load, "Review more") starts a fresh session.
        key={queue.dataUpdatedAt}
        initialItems={queue.data.items}
        stats={stats.data}
        filtered={Boolean(conceptId || sourceId)}
        onReviewMore={() => void queue.refetch()}
      />
    )
  }

  return (
    <>
      <PageHeader
        title="Review"
        description="Short spaced-repetition sessions built from your sources."
      />
      {body}
    </>
  )
}
