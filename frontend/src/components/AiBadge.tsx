import { Sparkles } from 'lucide-react'

import { Badge } from '@/components/ui/badge'

/** Marks generated text (CLAUDE.md rule 5). Text label, never color alone. */
export function AiBadge({ label = 'AI' }: { label?: string }) {
  return (
    <Badge variant="outline" className="gap-1 text-muted-foreground">
      <Sparkles aria-hidden="true" />
      {label}
      <span className="sr-only"> generated</span>
    </Badge>
  )
}
