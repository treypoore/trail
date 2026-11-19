import { CircleAlert, FileText, Info, Link2, Loader2, Mic, Plus } from 'lucide-react'
import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

import { useCreateSource } from './api'
import {
  checkUrl,
  MAX_SOURCE_CHARS,
  numberFormat,
  requestErrorMessage,
  sourceTitle,
} from './status'
import type { SourceCreate, SourceOut } from './types'

type Tab = 'link' | 'notes' | 'transcript'

interface AddSourceDialogProps {
  /** Custom trigger; defaults to an "Add source" button. */
  trigger?: ReactNode
  defaultTab?: Tab
  onCreated?: (source: SourceOut) => void
}

export function AddSourceDialog({ trigger, defaultTab = 'link', onCreated }: AddSourceDialogProps) {
  const [open, setOpen] = useState(false)
  const [formKey, setFormKey] = useState(0)

  const onOpenChange = (next: boolean) => {
    setOpen(next)
    // Fresh form each time it opens.
    if (!next) setFormKey((k) => k + 1)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogTrigger asChild>
        {trigger ?? (
          <Button className="h-11 sm:h-9">
            <Plus aria-hidden="true" />
            Add source
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="gap-5 p-5 sm:p-6">
        <DialogHeader className="text-left">
          <DialogTitle>Add a source</DialogTitle>
          <DialogDescription>
            Paste a link, your notes or a transcript. Trail processes it in the background.
          </DialogDescription>
        </DialogHeader>
        <AddSourceForm
          key={formKey}
          defaultTab={defaultTab}
          onDone={(source) => {
            onOpenChange(false)
            onCreated?.(source)
          }}
          onNavigate={() => onOpenChange(false)}
        />
      </DialogContent>
    </Dialog>
  )
}

interface AddSourceFormProps {
  defaultTab: Tab
  onDone: (source: SourceOut) => void
  onNavigate: () => void
}

export function AddSourceForm({ defaultTab, onDone, onNavigate }: AddSourceFormProps) {
  const [tab, setTab] = useState<Tab>(defaultTab)
  const [url, setUrl] = useState('')
  const [notesTitle, setNotesTitle] = useState('')
  const [notesText, setNotesText] = useState('')
  const [transcriptTitle, setTranscriptTitle] = useState('')
  const [transcriptText, setTranscriptText] = useState('')
  const [fieldError, setFieldError] = useState<string | null>(null)
  const [duplicate, setDuplicate] = useState<SourceOut | null>(null)
  const create = useCreateSource()

  const clearFeedback = () => {
    setFieldError(null)
    setDuplicate(null)
    if (create.isError) create.reset()
  }

  const buildBody = (): SourceCreate | string => {
    if (tab === 'link') {
      const check = checkUrl(url)
      return check.ok ? { kind: check.kind, url: check.url } : check.message
    }
    const text = tab === 'notes' ? notesText : transcriptText
    const title = (tab === 'notes' ? notesTitle : transcriptTitle).trim()
    if (!text.trim()) {
      return tab === 'notes' ? 'Paste or write some notes first.' : 'Paste the transcript first.'
    }
    if (text.length > MAX_SOURCE_CHARS) {
      return `That's ${numberFormat.format(text.length)} characters. The limit is ${numberFormat.format(MAX_SOURCE_CHARS)}; split it into smaller parts.`
    }
    return {
      kind: tab === 'notes' ? 'text_note' : 'transcript',
      text,
      ...(title ? { title } : {}),
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (create.isPending) return
    clearFeedback()
    const body = buildBody()
    if (typeof body === 'string') {
      setFieldError(body)
      return
    }
    create.mutate(body, {
      onSuccess: (res) => {
        if (res.duplicate) setDuplicate(res.source)
        else onDone(res.source)
      },
    })
  }

  const submitError = create.isError
    ? requestErrorMessage(create.error, "We couldn't add that source. Please try again.")
    : null

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-4">
      <Tabs
        value={tab}
        onValueChange={(v) => {
          setTab(v as Tab)
          clearFeedback()
        }}
      >
        <TabsList className="w-full">
          <TabsTrigger value="link">
            <Link2 aria-hidden="true" />
            Link
          </TabsTrigger>
          <TabsTrigger value="notes">
            <FileText aria-hidden="true" />
            Notes
          </TabsTrigger>
          <TabsTrigger value="transcript">
            <Mic aria-hidden="true" />
            Transcript
          </TabsTrigger>
        </TabsList>

        <TabsContent value="link" className="mt-3">
          <LinkFields url={url} setUrl={setUrl} error={tab === 'link' ? fieldError : null} />
        </TabsContent>
        <TabsContent value="notes" className="mt-3">
          <TextFields
            kindLabel="Your notes"
            placeholder="Paste or write what you learned…"
            title={notesTitle}
            setTitle={setNotesTitle}
            text={notesText}
            setText={setNotesText}
            error={tab === 'notes' ? fieldError : null}
          />
        </TabsContent>
        <TabsContent value="transcript" className="mt-3">
          <TextFields
            kindLabel="Transcript text"
            placeholder="Paste a podcast or video transcript. Timestamps are cleaned up for you."
            title={transcriptTitle}
            setTitle={setTranscriptTitle}
            text={transcriptText}
            setText={setTranscriptText}
            error={tab === 'transcript' ? fieldError : null}
          />
        </TabsContent>
      </Tabs>

      {duplicate ? (
        <div
          role="status"
          className="flex gap-3 rounded-lg border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950"
        >
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            This is already in your library as{' '}
            <span className="font-medium">“{sourceTitle(duplicate)}”</span>.{' '}
            <Link
              to={`/library/${duplicate.id}`}
              onClick={onNavigate}
              className="font-medium underline underline-offset-4"
            >
              Open it
            </Link>
          </p>
        </div>
      ) : null}

      {submitError ? (
        <p role="alert" className="flex gap-2 text-sm text-destructive">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {submitError}
        </p>
      ) : null}

      <Button type="submit" className="h-11 w-full sm:h-10" disabled={create.isPending}>
        {create.isPending ? (
          <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
        ) : null}
        {create.isPending ? 'Adding…' : 'Add to library'}
      </Button>
    </form>
  )
}

function FieldError({ id, message }: { id: string; message: string | null }) {
  if (!message) return null
  return (
    <p id={id} role="alert" className="text-sm text-destructive">
      {message}
    </p>
  )
}

function LinkFields({
  url,
  setUrl,
  error,
}: {
  url: string
  setUrl: (v: string) => void
  error: string | null
}) {
  const inputId = useId()
  const helpId = useId()
  const errorId = useId()
  return (
    <div className="grid gap-2">
      <Label htmlFor={inputId}>Article or YouTube link</Label>
      <Input
        id={inputId}
        type="url"
        inputMode="url"
        autoComplete="off"
        placeholder="https://"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={cn(helpId, error && errorId)}
        className="h-11"
      />
      <p id={helpId} className="text-sm text-muted-foreground">
        Articles are read automatically. YouTube links will ask you to paste the transcript.
      </p>
      <FieldError id={errorId} message={error} />
    </div>
  )
}

function TextFields({
  kindLabel,
  placeholder,
  title,
  setTitle,
  text,
  setText,
  error,
}: {
  kindLabel: string
  placeholder: string
  title: string
  setTitle: (v: string) => void
  text: string
  setText: (v: string) => void
  error: string | null
}) {
  const titleId = useId()
  const textId = useId()
  const counterId = useId()
  const errorId = useId()
  const over = text.length > MAX_SOURCE_CHARS
  return (
    <div className="grid gap-4">
      <div className="grid gap-2">
        <Label htmlFor={titleId}>
          Title <span className="font-normal text-muted-foreground">(optional)</span>
        </Label>
        <Input
          id={titleId}
          value={title}
          maxLength={300}
          onChange={(e) => setTitle(e.target.value)}
          className="h-11"
        />
      </div>
      <div className="grid gap-2">
        <Label htmlFor={textId}>{kindLabel}</Label>
        <Textarea
          id={textId}
          value={text}
          placeholder={placeholder}
          onChange={(e) => setText(e.target.value)}
          aria-invalid={error || over ? true : undefined}
          aria-describedby={cn(counterId, error && errorId)}
          className="h-48 field-sizing-fixed resize-y sm:h-56"
        />
        <p
          id={counterId}
          className={cn(
            'text-right text-xs tabular-nums',
            over ? 'font-medium text-destructive' : 'text-muted-foreground',
          )}
        >
          {numberFormat.format(text.length)} / {numberFormat.format(MAX_SOURCE_CHARS)} characters
        </p>
        <FieldError id={errorId} message={error} />
      </div>
    </div>
  )
}
