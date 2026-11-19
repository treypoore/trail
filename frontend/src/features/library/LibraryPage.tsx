import { Library } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function LibraryPage() {
  return (
    <>
      <PageHeader title="Library" description="Everything you've saved, in one place." />
      <EmptyState
        icon={Library}
        title="Your library is empty"
        description="Soon you'll paste a link, notes or a transcript here and Trail will process it in the background."
      />
    </>
  )
}
