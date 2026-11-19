import { Settings } from 'lucide-react'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'

export function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Account, review preferences and your data." />
      <EmptyState
        icon={Settings}
        title="Settings are on the way"
        description="Timezone, daily new-card limit, data export and account deletion will live here."
      />
    </>
  )
}
