import { useState } from 'react'

import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { splitAtQuote } from '@/features/concepts/highlight'
import { useChunk } from '@/features/sources/api'

interface Props {
  sourceId: string
  chunkId: string | null
  quote: string
  sourceTitle: string | null
}

/** "Show in source": a sheet that fetches the chunk and highlights the evidence quote. */
export function SourceTextSheet({ sourceId, chunkId, quote, sourceTitle }: Props) {
  const [open, setOpen] = useState(false)
  const chunk = useChunk(sourceId, chunkId ?? '', open && chunkId !== null)
  const split = chunk.data ? splitAtQuote(chunk.data.text, quote) : null

  if (!chunkId) return null

  return (
    <>
      <Button variant="ghost" size="sm" className="h-9" onClick={() => setOpen(true)}>
        Show in source
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="w-full gap-0 overflow-y-auto sm:max-w-lg">
          <SheetHeader className="pr-12">
            <SheetTitle className="text-xl break-words">{sourceTitle ?? 'Source text'}</SheetTitle>
            <SheetDescription>The passage this card was written from.</SheetDescription>
          </SheetHeader>
          <div className="p-4" aria-live="polite">
            {chunk.isPending ? (
              <Skeleton className="h-32 w-full" />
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
              <p className="text-sm leading-relaxed whitespace-pre-wrap">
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
            )}
          </div>
        </SheetContent>
      </Sheet>
    </>
  )
}
