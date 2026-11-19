import { MessagesSquare } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function TutorPage() {
  return (
    <>
      <PageHeader
        title="Tutor"
        description="Ask questions answered only from your own sources, with citations."
      />
      <EmptyState
        icon={MessagesSquare}
        title="No conversations yet"
        description="Once you've added sources, ask the tutor anything about them. Every answer cites where it came from."
      />
    </>
  )
}
