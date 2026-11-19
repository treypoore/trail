import { SendHorizontal } from 'lucide-react'
import { useId, useRef, useState, type KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

import { MAX_QUESTION_CHARS } from './api'

interface Props {
  disabled: boolean
  onSend: (question: string) => void
}

/** Enter sends, Shift+Enter inserts a newline. */
export function Composer({ disabled, onSend }: Props) {
  const [value, setValue] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)
  const id = useId()
  const trimmed = value.trim()
  const canSend = !disabled && trimmed.length > 0 && value.length <= MAX_QUESTION_CHARS

  const send = () => {
    if (!canSend) return
    onSend(trimmed)
    setValue('')
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      send()
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
      className="grid gap-1"
    >
      <label htmlFor={id} className="sr-only">
        Ask a question about your sources
      </label>
      <div className="flex items-end gap-2">
        <Textarea
          id={id}
          ref={ref}
          value={value}
          disabled={disabled}
          maxLength={MAX_QUESTION_CHARS}
          rows={2}
          placeholder="Ask about your sources…"
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={onKeyDown}
          className="max-h-40 min-h-12 min-w-0 resize-none"
        />
        <Button type="submit" size="icon" className="size-11 shrink-0" disabled={!canSend}>
          <SendHorizontal aria-hidden="true" />
          <span className="sr-only">Send</span>
        </Button>
      </div>
      <p className="text-right text-xs text-muted-foreground" aria-live="off">
        {value.length}/{MAX_QUESTION_CHARS}
      </p>
    </form>
  )
}
