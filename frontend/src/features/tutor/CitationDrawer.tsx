import { ExternalLink, FileQuestion } from 'lucide-react'
import type { RefObject } from 'react'
import { Link } from 'react-router'

import { Skeleton } from '@/components/ui/skeleton'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { splitAtQuote } from '@/features/concepts/highlight'
import { useChunk } from '@/features/sources/api'
import { ApiError } from '@/lib/api'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  sourceId: string
  chunkId: string
  citedText: string
  sourceTitle: string | null
  /** The chip that opened the drawer; focus goes back to it on close. */
  returnFocusRef?: RefObject<HTMLElement | null>
}

/** Shows the cited chunk with the cited passage highlighted, and links to the source. */
export function CitationDrawer({
  open,
  onOpenChange,
  sourceId,
  chunkId,
  citedText,
  sourceTitle,
  returnFocusRef,
}: Props) {
  const chunk = useChunk(sourceId, chunkId, open)
  const missing = chunk.error instanceof ApiError && chunk.error.status === 404
  const split = chunk.data ? splitAtQuote(chunk.data.text, citedText) : null

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        className="w-full gap-0 overflow-y-auto sm:max-w-lg"
        onCloseAutoFocus={(event) => {
          if (returnFocusRef?.current) {
            event.preventDefault()
            returnFocusRef.current.focus()
          }
        }}
      >
        <SheetHeader className="pr-12">
          <SheetTitle className="text-xl [overflow-wrap:anywhere]">
            {sourceTitle ?? 'Source text'}
          </SheetTitle>
          <SheetDescription>The passage the tutor cited.</SheetDescription>
        </SheetHeader>
        <div className="grid gap-4 p-4" aria-live="polite">
          {chunk.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : missing ? (
            <div role="status" className="flex flex-col items-center gap-2 py-6 text-center">
              <FileQuestion className="size-6 text-muted-foreground" aria-hidden="true" />
              <p className="font-medium">This passage is no longer available</p>
              <p className="text-sm text-muted-foreground">
                The source it came from was deleted or re-processed.
              </p>
            </div>
          ) : chunk.isError ? (
            <p role="alert" className="text-sm text-destructive">
              Couldn't load the source text.{' '}
              <button
                type="button"
                className="underline underline-offset-4"
                onClick={() => void chunk.refetch()}
              >
                Try again
              </button>
            </p>
          ) : (
            <>
              <p className="text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
                {split ? (
                  <>
                    {split.before}
                    <mark className="rounded-sm bg-emerald-200 px-0.5 text-foreground">
                      {split.match}
                    </mark>
                    {split.after}
                  </>
                ) : (
                  chunk.data.text
                )}
              </p>
              <Link
                to={`/library/${sourceId}`}
                className="inline-flex items-center gap-1 text-sm text-primary underline-offset-4 hover:underline"
              >
                Open source
                <ExternalLink className="size-3.5" aria-hidden="true" />
              </Link>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}
