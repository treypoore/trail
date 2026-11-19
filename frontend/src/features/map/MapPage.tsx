import { Waypoints } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function MapPage() {
  return (
    <>
      <PageHeader title="Map" description="See how the ideas across your sources connect." />
      <EmptyState
        icon={Waypoints}
        title="Your map is empty"
        description="Concepts and the links between them will appear here as your sources are processed."
      />
    </>
  )
}
