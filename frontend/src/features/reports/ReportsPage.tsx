import { ChartLine } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function ReportsPage() {
  return (
    <>
      <PageHeader
        title="Reports"
        description="Weekly summaries of what you learned against your goal."
      />
      <EmptyState
        icon={ChartLine}
        title="No reports yet"
        description="Your first weekly report arrives after a week of saving and reviewing."
      />
    </>
  )
}
