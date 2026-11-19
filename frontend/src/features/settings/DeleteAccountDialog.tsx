import { Loader2, RotateCw, Trash2 } from 'lucide-react'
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
import { ApiError } from '@/lib/api'
import { supabase } from '@/lib/supabase'

export const CONFIRM_WORD = 'DELETE'

/** 502 from DELETE /me: the data is gone, but the Supabase sign-in wasn't removed. Retry is safe. */
const INCOMPLETE_CODE = 'account_delete_incomplete'

function isIncomplete(error: unknown): boolean {
  return error instanceof ApiError && error.code === INCOMPLETE_CODE
}

export function DeleteAccountDialog() {
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState('')
  const deleteAccount = useDeleteAccount()
  const navigate = useNavigate()
  const inputId = useId()
  const helpId = useId()
  const confirmed = typed === CONFIRM_WORD
  // After a partial delete the account is tombstoned: every other call (including GET /me) now
  // returns 401, which makes api.ts sign out. So don't refetch or invalidate ['me'] here; DELETE is
  // the one call the server still accepts, and retrying it is idempotent.
  // Sticky across the retry (a new mutate() clears `error` while it is pending).
  const [incomplete, setIncomplete] = useState(false)

  const onOpenChange = (next: boolean) => {
    if (deleteAccount.isPending) return
    setOpen(next)
    if (!next) {
      setTyped('')
      setIncomplete(false)
      deleteAccount.reset()
    }
  }

  const runDelete = () => {
    deleteAccount.mutate(undefined, {
      onSuccess: async () => {
        // The auth user is already gone server-side, so only clear the local session.
        await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined)
        await navigate('/login', { replace: true })
      },
      // Once the data is gone, a later failure (e.g. offline) must not claim nothing was deleted.
      onError: (error) => setIncomplete((was) => was || isIncomplete(error)),
    })
  }

  const onConfirm = () => {
    if (!confirmed || incomplete) return
    runDelete()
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
            disabled={deleteAccount.isPending || incomplete}
          />
          <p id={helpId} className="text-sm text-muted-foreground">
            Case-sensitive.
          </p>
          {deleteAccount.isError ? (
            <p role="alert" className="text-sm text-destructive">
              {incomplete
                ? "Your data was deleted, but your sign-in couldn't be removed. Try again."
                : "Your account wasn't deleted. Please try again in a moment."}
            </p>
          ) : null}

          <AlertDialogFooter className="mt-2">
            <AlertDialogCancel disabled={deleteAccount.isPending}>Cancel</AlertDialogCancel>
            {incomplete ? (
              <Button
                type="button"
                variant="destructive"
                onClick={runDelete}
                disabled={deleteAccount.isPending}
              >
                {deleteAccount.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden="true" />
                ) : (
                  <RotateCw aria-hidden="true" />
                )}
                {deleteAccount.isPending ? 'Retrying…' : 'Retry'}
              </Button>
            ) : (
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
            )}
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}
