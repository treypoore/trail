import { Link } from 'react-router'

import { AiBadge } from '@/components/AiBadge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

import type { Citation, MessageOut } from './api'

interface MessageProps {
  message: MessageOut
  onCite: (citation: Citation, trigger: HTMLButtonElement) => void
}

export function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] min-w-0 rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm whitespace-pre-wrap text-primary-foreground [overflow-wrap:anywhere]">
        {text}
      </p>
    </div>
  )
}

function CitationChip({
  citation,
  onCite,
}: {
  citation: Citation
  onCite: MessageProps['onCite']
}) {
  return (
    <button
      type="button"
      aria-label={`Citation ${citation.n}: ${citation.source_title ?? 'Untitled source'}`}
      onClick={(event) => onCite(citation, event.currentTarget)}
      className={cn(
        'mx-0.5 inline-flex h-6 min-w-6 items-center justify-center rounded-md border bg-accent px-1.5 align-baseline text-xs font-semibold text-accent-foreground',
        'hover:bg-accent/70 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none',
      )}
    >
      [{citation.n}]
    </button>
  )
}

export function NotInSources() {
  return (
    <div className="grid gap-3">
      <p className="text-sm">I couldn't find that in your sources.</p>
      <p className="text-sm text-muted-foreground">
        The tutor only answers from what you've saved. Add a source that covers it, then ask again.
      </p>
      <div>
        <Button asChild variant="outline" size="sm">
          <Link to="/library">Add a source</Link>
        </Button>
      </div>
    </div>
  )
}

export function AssistantMessage({ message, onCite }: MessageProps) {
  return (
    <div className="flex">
      <div className="grid max-w-full min-w-0 gap-2 rounded-2xl rounded-bl-sm border bg-card px-4 py-3 sm:max-w-[90%]">
        <div>
          <AiBadge />
        </div>
        {message.grounded !== false ? (
          <>
            <p className="text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
              {(message.segments?.length ?? 0) > 0
                ? message.segments?.map((segment, i) => (
                    <span key={i}>
                      {segment.text}
                      {(segment.citations ?? []).map((citation) => (
                        <CitationChip key={citation.n} citation={citation} onCite={onCite} />
                      ))}
                    </span>
                  ))
                : message.content}
            </p>
            {message.partial ? (
              <p className="text-xs text-muted-foreground">
                Some of this answer isn't directly cited.
              </p>
            ) : null}
          </>
        ) : (
          <NotInSources />
        )}
      </div>
    </div>
  )
}

export function TypingIndicator() {
  return (
    <div className="flex" role="status" aria-label="The tutor is writing an answer">
      <div className="flex items-center gap-1 rounded-2xl rounded-bl-sm border bg-card px-4 py-3">
        {[0, 150, 300].map((delay) => (
          <span
            key={delay}
            style={{ animationDelay: `${delay}ms` }}
            className="size-2 rounded-full bg-muted-foreground/60 motion-safe:animate-bounce"
          />
        ))}
        <span className="sr-only">Thinking…</span>
      </div>
    </div>
  )
}
