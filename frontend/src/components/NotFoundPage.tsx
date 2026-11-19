import { Compass } from 'lucide-react'
import { Link } from 'react-router'

import { EmptyState } from '@/components/EmptyState'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <EmptyState
      icon={Compass}
      title="Page not found"
      description="That page doesn't exist. It may have moved, or the link may be wrong."
      action={
        <Button asChild variant="outline">
          <Link to="/">Back to Today</Link>
        </Button>
      }
    />
  )
}
