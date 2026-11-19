import { Layers } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function ReviewPage() {
  return (
    <>
      <PageHeader
        title="Review"
        description="Short spaced-repetition sessions built from your sources."
      />
      <EmptyState
        icon={Layers}
        title="No cards due"
        description="Cards appear here once Trail has generated questions from your sources."
      />
    </>
  )
}
