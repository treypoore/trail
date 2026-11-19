import { Ellipsis, Pause, Pencil, Trash2 } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'

import { Button } from '@/components/ui/button'

const itemClass =
  'flex cursor-default items-center gap-2 rounded-sm px-2 py-2 text-sm outline-none select-none data-[highlighted]:bg-accent data-[highlighted]:text-accent-foreground'

interface Props {
  onEdit: () => void
  onSuspend: () => void
  onDelete: () => void
  disabled?: boolean
}

/** The "⋯" menu on the review card: Edit, Suspend, Delete. */
export function CardMenu({ onEdit, onSuspend, onDelete, disabled }: Props) {
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button variant="ghost" size="icon" aria-label="Card options" disabled={disabled}>
          <Ellipsis aria-hidden="true" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={4}
          className="z-50 min-w-40 rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
        >
          <DropdownMenu.Item className={itemClass} onSelect={onEdit}>
            <Pencil className="size-4" aria-hidden="true" />
            Edit
          </DropdownMenu.Item>
          <DropdownMenu.Item className={itemClass} onSelect={onSuspend}>
            <Pause className="size-4" aria-hidden="true" />
            Suspend
          </DropdownMenu.Item>
          <DropdownMenu.Item className={`${itemClass} text-destructive`} onSelect={onDelete}>
            <Trash2 className="size-4" aria-hidden="true" />
            Delete
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
