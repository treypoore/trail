import { Loader2, Trash2 } from 'lucide-react'
import { useId, useState } from 'react'
import { useNavigate } from 'react-router'

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useDeleteAccount } from '@/features/settings/api'
import { supabase } from '@/lib/supabase'

export const CONFIRM_WORD = 'DELETE'

export function DeleteAccountDialog() {
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const deleteAccount = useDeleteAccount()
  const navigate = useNavigate()
  const inputId = useId()
  const helpId = useId()
  const confirmed = typed === CONFIRM_WORD

  const onOpenChange = (next: boolean) => {
    if (deleteAccount.isPending) return
    setOpen(next)
    if (!next) {
      setTyped('')
      deleteAccount.reset()
    }
  }

  const onConfirm = () => {
    if (!confirmed) return
    deleteAccount.mutate(undefined, {
      onSuccess: async () => {
        // The auth user is already gone server-side, so only clear the local session.
        await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
        await navigate('/login', { replace: true })
      },
    })
  }

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogTrigger asChild>
        <Button variant="destructive" className="h-11 sm:h-9">
          <Trash2 aria-hidden="true" />
          Delete account
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete your account?</AlertDialogTitle>
          <AlertDialogDescription>
            This permanently deletes your sources, concepts, cards, review history, tutor chats and
            reports, then your sign-in. Export your data first if you want a copy.
          </AlertDialogDescription>
        </AlertDialogHeader>

        <form
          className="grid gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            onConfirm()
          }}
        >
          <Label htmlFor={inputId}>
            Type <span className="font-mono font-semibold">{CONFIRM_WORD}</span> to confirm
          </Label>
          <Input
            id={inputId}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            aria-describedby={helpId}
            className="h-11 font-mono"
            disabled={deleteAccount.isPending}
          />
          <p id={helpId} className="text-sm text-muted-foreground">
            Case-sensitive.
          </p>
          {deleteAccount.isError ? (
            <p role="alert" className="text-sm text-destructive">
              Your account wasn't deleted. Please try again in a moment.
            </p>
          ) : null}

          <AlertDialogFooter className="mt-2">
            <AlertDialogCancel disabled={deleteAccount.isPending}>Cancel</AlertDialogCancel>
            <Button
              type="submit"
              variant="destructive"
              disabled={!confirmed || deleteAccount.isPending}
            >
              {deleteAccount.isPending ? (
                <Loader2 className="animate-spin" aria-hidden="true" />
              ) : null}
              {deleteAccount.isPending ? 'Deleting…' : 'Delete my account'}
            </Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}
