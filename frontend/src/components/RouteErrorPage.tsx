import { useEffect } from 'react'
import { Link, useRouteError } from 'react-router'

import { ErrorState } from '@/components/ErrorState'
import { Button } from '@/components/ui/button'

/**
 * Route-level error boundary (BUG-029). A render error in any screen shows this friendly
 * message instead of React Router's raw "Unexpected Application Error" page. Error details go
 * to the console only, never onto the page.
 */
export function RouteErrorPage() {
  const error = useRouteError()

  useEffect(() => {
    console.error('Unhandled UI error', error)
  }, [error])

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-4 p-4">
      <ErrorState
        title="Something went wrong on this page"
        description="Your data is safe. Try again, or go back to Today."
        onRetry={() => window.location.reload()}
      />
      <Button asChild variant="outline" className="self-start">
        <Link to="/">Back to Today</Link>
      </Button>
    </div>
  )
}
