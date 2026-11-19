import { CircleCheck } from 'lucide-react'

import { ErrorState } from '@/components/ErrorState'
import { Skeleton } from '@/components/ui/skeleton'
import { useHealth } from '@/features/today/api'

/** Shows API liveness. Status is conveyed by text and icon, never color alone. */
export function ApiStatus() {
  const health = useHealth()

  if (health.isPending) {
    return (
      <div className="flex items-center gap-3 rounded-xl border bg-card p-5" aria-busy="true">
        <Skeleton className="size-5 rounded-full" />
        <Skeleton className="h-4 w-28" />
        <span className="sr-only" role="status">
          Checking API…
        </span>
      </div>
    )
  }

  if (health.isError) {
    return (
      <ErrorState
        title="API: unreachable"
        description="Trail can't reach its server right now. Check that the API is running, then try again."
        onRetry={() => void health.refetch()}
        retrying={health.isFetching}
      />
    )
  }

  return (
    <div className="flex items-center gap-3 rounded-xl border bg-card p-5" role="status">
      <CircleCheck className="size-5 text-primary" aria-hidden="true" />
      <p className="font-medium">API: {health.data.status}</p>
    </div>
  )
}
