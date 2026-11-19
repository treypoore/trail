import { Plus, Sprout } from 'lucide-react'
import { Link } from 'react-router'

import { EmptyState } from '@/components/EmptyState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { ApiStatus } from '@/features/today/ApiStatus'

export function TodayPage() {
  return (
    <>
      <PageHeader title="Today" description="Your reviews, new ideas and progress at a glance." />
      <div className="grid gap-6">
        <section aria-labelledby="system-status">
          <h2 id="system-status" className="mb-3 text-sm font-medium text-muted-foreground">
            System status
          </h2>
          <ApiStatus />
        </section>
        <EmptyState
          icon={Sprout}
          title="Nothing to review yet"
          description="Save a podcast, video or article and Trail will turn it into a concept map and a short daily review."
          action={
            <Button asChild>
              <Link to="/library">
                <Plus aria-hidden="true" />
                Add your first source
              </Link>
            </Button>
          }
        />
      </div>
    </>
  )
}
