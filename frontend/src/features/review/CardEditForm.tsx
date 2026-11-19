import { Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

import type { CardPatch, ReviewCard } from './types'

interface Props {
  card: ReviewCard
  saving: boolean
  error: string | null
  onSave: (patch: CardPatch) => void
  onCancel: () => void
}

/** Inline edit for a card's question, answer and explanation (edits are logged server-side). */
export function CardEditForm({ card, saving, error, onSave, onCancel }: Props) {
  const [front, setFront] = useState(card.front)
  const [back, setBack] = useState(card.back)
  const [explanation, setExplanation] = useState(card.explanation ?? '')
  const valid = front.trim().length > 0 && back.trim().length > 0

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!valid || saving) return
    const patch: CardPatch = {}
    if (front !== card.front) patch.front = front.trim()
    if (back !== card.back) patch.back = back.trim()
    if (explanation !== (card.explanation ?? '')) patch.explanation = explanation.trim() || null
    if (Object.keys(patch).length === 0) onCancel()
    else onSave(patch)
  }

  return (
    <form onSubmit={submit} className="grid gap-4" aria-label="Edit card">
      <div className="grid gap-1.5">
        <Label htmlFor="card-front">Question</Label>
        <Textarea
          id="card-front"
          value={front}
          onChange={(e) => setFront(e.target.value)}
          rows={3}
          autoFocus
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="card-back">Answer</Label>
        <Textarea id="card-back" value={back} onChange={(e) => setBack(e.target.value)} rows={3} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="card-explanation">Explanation (optional)</Label>
        <Textarea
          id="card-explanation"
          value={explanation}
          onChange={(e) => setExplanation(e.target.value)}
          rows={3}
        />
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
        <Button type="submit" disabled={!valid || saving}>
          {saving ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          Save changes
        </Button>
      </div>
    </form>
  )
}
