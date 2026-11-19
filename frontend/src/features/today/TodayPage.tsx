import { ArrowRight, FileText, Link2, Plus } from 'lucide-react'
import { Link } from 'react-router'

import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { AddSourceDialog } from '@/features/sources/AddSourceDialog'
import { useSources } from '@/features/sources/api'
import { SourceList, SourceListSkeleton } from '@/features/sources/SourceList'
import { TodayHero } from '@/features/review/TodayHero'
import { ApiStatus } from '@/features/today/ApiStatus'

export function TodayPage() {
  return (
    <>
      <PageHeader title="Today" description="Your reviews, new ideas and progress at a glance." />
      <div className="grid gap-8">
        <TodayHero />
        <AddBox />
        <RecentSources />
        <section aria-labelledby="system-status">
          <h2 id="system-status" className="mb-3 text-sm font-medium text-muted-foreground">
            System status
          </h2>
          <ApiStatus />
        </section>
      </div>
    </>
  )
}

function AddBox() {
  return (
    <section
      aria-labelledby="add-box-heading"
      className="rounded-xl border bg-card p-5 shadow-xs sm:p-6"
    >
      <h2 id="add-box-heading" className="text-lg font-semibold">
        Paste something you learned from recently
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        An article link, your notes or a podcast transcript. Trail pulls out the ideas and writes
        review questions for you.
      </p>
      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
        <AddSourceDialog
          defaultTab="link"
          trigger={
            <Button className="h-11 sm:h-10">
              <Link2 aria-hidden="true" />
              Paste a link
            </Button>
          }
        />
        <AddSourceDialog
          defaultTab="notes"
          trigger={
            <Button variant="outline" className="h-11 sm:h-10">
              <FileText aria-hidden="true" />
              Paste notes or a transcript
            </Button>
          }
        />
      </div>
    </section>
  )
}

function RecentSources() {
  const sources = useSources({ limit: 5 })

  let body
  if (sources.isPending) {
    body = <SourceListSkeleton rows={3} />
  } else if (sources.isError) {
    body = (
      <ErrorState
        title="Couldn't load your recent sources"
        description="Check your connection and try again."
        onRetry={() => void sources.refetch()}
        retrying={sources.isFetching}
      />
    )
  } else if (sources.data.items.length === 0) {
    body = (
      <div className="rounded-xl border border-dashed bg-card px-5 py-8 text-center text-sm text-muted-foreground">
        <p>No sources yet. Add your first one above and it will show up here.</p>
        <AddSourceDialog
          trigger={
            <Button variant="link" className="mt-1">
              <Plus aria-hidden="true" />
              Add your first source
            </Button>
          }
        />
      </div>
    )
  } else {
    body = <SourceList sources={sources.data.items.slice(0, 5)} label="Recent sources" />
  }

  return (
    <section aria-labelledby="recent-sources">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 id="recent-sources" className="text-base font-semibold">
          Recent sources
        </h2>
        <Link
          to="/library"
          className="inline-flex items-center gap-1 rounded-sm text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          View library
          <ArrowRight className="size-3.5" aria-hidden="true" />
        </Link>
      </div>
      {body}
    </section>
  )
}
