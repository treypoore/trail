import { ArrowLeft, MessagesSquare } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useConcept } from '@/features/concepts/api'
import { useSource } from '@/features/sources/api'
import { ApiError } from '@/lib/api'

import { useAsk, useThread } from './api'
import { CitationDrawer } from './CitationDrawer'
import { Composer } from './Composer'
import { tutorFailure } from './errors'
import { AssistantMessage, TypingIndicator, UserBubble } from './Messages'
import type { Citation, TutorScope } from './api'

export function ScopeLabel({ scope }: { scope: TutorScope }) {
  if (scope.type === 'source') return <SourceScope id={scope.id} />
  if (scope.type === 'concept') return <ConceptScope id={scope.id} />
  return <>All my sources</>
}

export function SourceScope({ id }: { id: string }) {
  const source = useSource(id)
  return <>{source.data ? `Source: ${source.data.title ?? 'Untitled'}` : 'One source'}</>
}

export function ConceptScope({ id }: { id: string }) {
  const concept = useConcept(id)
  return <>{concept.data ? `Concept: ${concept.data.name}` : 'One concept'}</>
}

export function ThreadPage() {
  const { threadId = '' } = useParams()
  const thread = useThread(threadId)
  const ask = useAsk(threadId)
  const [failed, setFailed] = useState<{ question: string; error: unknown } | null>(null)
  const [active, setActive] = useState<{ citation: Citation; trigger: HTMLElement } | null>(null)
  const triggerRef = useRef<HTMLElement | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  const messageCount = thread.data?.messages.length ?? 0
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'end' })
  }, [messageCount, ask.isPending, failed])

  const send = (question: string) => {
    setFailed(null)
    ask.mutate(question, { onError: (error) => setFailed({ question, error }) })
  }

  const back = (
    <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2">
      <Link to="/tutor">
        <ArrowLeft aria-hidden="true" />
        All chats
      </Link>
    </Button>
  )

  if (thread.isPending) {
    return (
      <div role="status" aria-busy="true" aria-label="Loading conversation" className="grid gap-4">
        {back}
        <Skeleton className="h-10 w-2/3 self-end justify-self-end" />
        <Skeleton className="h-24 w-4/5" />
      </div>
    )
  }
  if (thread.isError) {
    const notFound = thread.error instanceof ApiError && thread.error.status === 404
    return (
      <div className="grid gap-4">
        {back}
        {notFound ? (
          <EmptyState
            icon={MessagesSquare}
            title="Conversation not found"
            description="It may have been deleted."
            action={
              <Button asChild>
                <Link to="/tutor">Start a new chat</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="Couldn't load this conversation"
            description="Something went wrong on our side or your connection dropped."
            onRetry={() => void thread.refetch()}
            retrying={thread.isFetching}
          />
        )}
      </div>
    )
  }

  const { messages, thread: info } = thread.data
  const failure = failed ? tutorFailure(failed.error) : null

  return (
    <div className="flex min-h-[calc(100dvh-10rem)] flex-col">
      <header className="mb-4">
        {back}
        <h1 className="text-xl font-semibold tracking-tight [overflow-wrap:anywhere]">
          {info.title ?? 'New conversation'}
        </h1>
        <p className="text-sm text-muted-foreground">
          <ScopeLabel scope={info.scope} />
        </p>
      </header>

      <div
        role="log"
        aria-live="polite"
        aria-label="Conversation"
        className="grid flex-1 content-start gap-4 pb-4"
      >
        {messages.length === 0 && !ask.isPending ? (
          <p className="py-10 text-center text-sm text-muted-foreground">
            Ask a question. Answers come only from your sources, with citations.
          </p>
        ) : null}
        {messages.map((message) =>
          message.role === 'user' ? (
            <UserBubble key={message.id} text={message.content} />
          ) : (
            <AssistantMessage
              key={message.id}
              message={message}
              onCite={(citation, trigger) => {
                triggerRef.current = trigger
                setActive({ citation, trigger })
              }}
            />
          ),
        )}
        {failed && failure ? (
          <div className="grid gap-2">
            <UserBubble text={failed.question} />
            <div
              role="alert"
              className="flex flex-col items-start gap-2 rounded-xl border border-destructive/40 bg-card p-3 text-sm"
            >
              <p>{failure.message}</p>
              {failure.retryable ? (
                <Button size="sm" variant="outline" onClick={() => send(failed.question)}>
                  Retry
                </Button>
              ) : null}
            </div>
          </div>
        ) : null}
        {ask.isPending ? <TypingIndicator /> : null}
        <div ref={endRef} />
      </div>

      <div className="sticky bottom-[calc(3.75rem+env(safe-area-inset-bottom))] z-20 -mx-4 border-t bg-background/95 px-4 pt-3 pb-2 backdrop-blur sm:-mx-6 sm:px-6 md:bottom-0 md:mx-0 md:px-0">
        <Composer disabled={ask.isPending} onSend={send} />
      </div>

      {active ? (
        <CitationDrawer
          open
          onOpenChange={(open) => !open && setActive(null)}
          sourceId={active.citation.source_id}
          chunkId={active.citation.chunk_id}
          citedText={active.citation.cited_text}
          sourceTitle={active.citation.source_title ?? null}
          returnFocusRef={triggerRef}
        />
      ) : null}
    </div>
  )
}
