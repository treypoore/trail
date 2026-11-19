import { CircleCheck, Download, Loader2, LogOut, MonitorSmartphone } from 'lucide-react'
import { type FormEvent, type ReactNode, useId, useState } from 'react'

import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select'
import { Skeleton } from '@/components/ui/skeleton'
import { useSignOut } from '@/features/auth/useSignOut'
import { useExportData, useMe, useUpdateMe } from '@/features/settings/api'
import { DeleteAccountDialog } from '@/features/settings/DeleteAccountDialog'
import {
  browserTimeZone,
  DAILY_LIMIT_MAX,
  DAILY_LIMIT_MIN,
  listTimeZones,
  RETENTION_MAX_PCT,
  RETENTION_MIN_PCT,
  retentionToPercent,
  validateDailyLimit,
} from '@/features/settings/preferences'
import type { MeOut, MeUpdate } from '@/features/settings/types'
import { ApiError } from '@/lib/api'

function Section({
  title,
  description,
  children,
  tone = 'default',
}: {
  title: string
  description?: string
  children: ReactNode
  tone?: 'default' | 'danger'
}) {
  const headingId = useId()
  return (
    <section
      aria-labelledby={headingId}
      className={
        tone === 'danger'
          ? 'rounded-xl border border-destructive/30 bg-card p-5 sm:p-6'
          : 'rounded-xl border bg-card p-5 sm:p-6'
      }
    >
      <h2 id={headingId} className="text-base font-semibold">
        {title}
      </h2>
      {description ? <p className="mt-1 text-sm text-muted-foreground">{description}</p> : null}
      <div className="mt-5">{children}</div>
    </section>
  )
}

function SettingsSkeleton() {
  return (
    <div className="grid gap-6" aria-busy="true">
      <span className="sr-only" role="status">
        Loading your settings…
      </span>
      {[0, 1, 2].map((i) => (
        <div key={i} className="grid gap-4 rounded-xl border bg-card p-5 sm:p-6">
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-64 max-w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ))}
    </div>
  )
}

function saveErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return "Couldn't reach Trail. Check your connection and try again."
    if (error.status === 422)
      return 'One of those values is out of range. Check them and try again.'
  }
  return "Your changes weren't saved. Please try again."
}

function PreferencesForm({ me }: { me: MeOut }) {
  const update = useUpdateMe()
  const deviceZone = browserTimeZone()
  const [timezone, setTimezone] = useState(me.timezone)
  const [dailyLimit, setDailyLimit] = useState(String(me.daily_new_card_limit))
  const [retentionPct, setRetentionPct] = useState(retentionToPercent(me.desired_retention))
  const [savedAt, setSavedAt] = useState<number | null>(null)
  const zones = listTimeZones([me.timezone, deviceZone])
  const limitError = validateDailyLimit(dailyLimit)
  const ids = { tz: useId(), limit: useId(), limitHelp: useId(), ret: useId(), retHelp: useId() }

  const patch: MeUpdate = {}
  if (timezone !== me.timezone) patch.timezone = timezone
  if (!limitError && Number(dailyLimit) !== me.daily_new_card_limit) {
    patch.daily_new_card_limit = Number(dailyLimit)
  }
  if (retentionPct !== retentionToPercent(me.desired_retention)) {
    patch.desired_retention = retentionPct / 100
  }
  const dirty = Object.keys(patch).length > 0

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (limitError || !dirty) return
    setSavedAt(null)
    update.mutate(patch, { onSuccess: () => setSavedAt(Date.now()) })
  }

  return (
    <form onSubmit={onSubmit} className="grid gap-6" aria-label="Review preferences">
      <div className="grid gap-2">
        <Label htmlFor={ids.tz}>Timezone</Label>
        <NativeSelect
          id={ids.tz}
          value={timezone}
          onChange={(e) => setTimezone(e.target.value)}
          className="h-11"
        >
          {zones.map((zone) => (
            <NativeSelectOption key={zone} value={zone}>
              {zone.replaceAll('_', ' ')}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <div className="grid justify-items-start gap-1 text-sm text-muted-foreground">
          <span>Your day (and the daily new-card limit) resets at midnight here.</span>
          {timezone !== deviceZone ? (
            <Button
              type="button"
              variant="link"
              size="sm"
              className="h-auto max-w-full shrink px-0 text-left whitespace-normal"
              onClick={() => setTimezone(deviceZone)}
            >
              <MonitorSmartphone aria-hidden="true" />
              <span>Use this device's timezone ({deviceZone.replaceAll('_', ' ')})</span>
            </Button>
          ) : null}
        </div>
      </div>

      <div className="grid gap-2">
        <Label htmlFor={ids.limit}>New cards per day</Label>
        <Input
          id={ids.limit}
          type="number"
          inputMode="numeric"
          min={DAILY_LIMIT_MIN}
          max={DAILY_LIMIT_MAX}
          step={1}
          value={dailyLimit}
          onChange={(e) => setDailyLimit(e.target.value)}
          aria-invalid={limitError ? true : undefined}
          aria-describedby={ids.limitHelp}
          className="h-11 max-w-32"
        />
        <p
          id={ids.limitHelp}
          className={limitError ? 'text-sm text-destructive' : 'text-sm text-muted-foreground'}
        >
          {limitError ??
            `How many never-seen cards Review introduces each day (${DAILY_LIMIT_MIN}–${DAILY_LIMIT_MAX}). Due reviews are never capped.`}
        </p>
      </div>

      <div className="grid gap-2">
        <div className="flex items-baseline justify-between gap-4">
          <Label htmlFor={ids.ret}>Desired retention</Label>
          <span className="text-sm font-semibold tabular-nums" aria-hidden="true">
            {retentionPct}%
          </span>
        </div>
        <input
          id={ids.ret}
          type="range"
          min={RETENTION_MIN_PCT}
          max={RETENTION_MAX_PCT}
          step={1}
          value={retentionPct}
          onChange={(e) => setRetentionPct(Number(e.target.value))}
          aria-valuetext={`${retentionPct}%`}
          aria-describedby={ids.retHelp}
          className="h-11 w-full cursor-pointer accent-primary focus-visible:outline-none focus-visible:[&::-webkit-slider-thumb]:ring-[3px]"
        />
        <p id={ids.retHelp} className="text-sm text-muted-foreground">
          The chance you'll still remember a card when it comes back. Higher means more frequent
          reviews; {retentionToPercent(0.9)}% is a good balance.
        </p>
      </div>

      {update.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {saveErrorMessage(update.error)}
        </p>
      ) : null}

      <div className="flex items-center gap-3">
        <Button
          type="submit"
          className="h-11 sm:h-9"
          disabled={!dirty || !!limitError || update.isPending}
        >
          {update.isPending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
          {update.isPending ? 'Saving…' : 'Save preferences'}
        </Button>
        <span role="status" className="flex items-center gap-1.5 text-sm text-muted-foreground">
          {savedAt && !dirty && !update.isPending ? (
            <>
              <CircleCheck className="size-4 text-primary" aria-hidden="true" />
              Saved
            </>
          ) : null}
        </span>
      </div>
    </form>
  )
}

function ExportButton() {
  const exportData = useExportData()
  return (
    <div className="grid gap-3">
      <div>
        <Button
          variant="outline"
          className="h-11 sm:h-9"
          onClick={() => exportData.mutate()}
          disabled={exportData.isPending}
        >
          {exportData.isPending ? (
            <Loader2 className="animate-spin" aria-hidden="true" />
          ) : (
            <Download aria-hidden="true" />
          )}
          {exportData.isPending ? 'Preparing export…' : 'Export my data'}
        </Button>
      </div>
      {exportData.isError ? (
        <p role="alert" className="text-sm text-destructive">
          The export didn't download. Please try again.
        </p>
      ) : null}
      {exportData.isSuccess ? (
        <p role="status" className="text-sm text-muted-foreground">
          Export downloaded. Check your downloads folder.
        </p>
      ) : null}
    </div>
  )
}

function formatMemberSince(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })
}

export function SettingsPage() {
  const me = useMe()
  const signOut = useSignOut()

  let body: ReactNode
  if (me.isPending) {
    body = <SettingsSkeleton />
  } else if (me.isError) {
    body = (
      <ErrorState
        title="Couldn't load your settings"
        description="Trail couldn't reach your account just now. Check your connection, then try again."
        onRetry={() => void me.refetch()}
        retrying={me.isFetching}
      />
    )
  } else {
    const memberSince = formatMemberSince(me.data.created_at)
    body = (
      <div className="grid gap-6">
        <Section title="Account">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="truncate font-medium">{me.data.email}</p>
              {memberSince ? (
                <p className="text-sm text-muted-foreground">Member since {memberSince}</p>
              ) : null}
            </div>
            <Button variant="outline" className="h-11 sm:h-9" onClick={() => void signOut()}>
              <LogOut aria-hidden="true" />
              Sign out
            </Button>
          </div>
        </Section>

        <Section
          title="Review preferences"
          description="These shape your daily review queue. Changes apply from your next review."
        >
          {/* Local edits start from the saved values; after a save they match again (not dirty). */}
          <PreferencesForm key={me.data.id} me={me.data} />
        </Section>

        <Section
          title="Your data"
          description="Download everything Trail stores for you (sources, concepts, cards, reviews, tutor chats and reports) as JSON."
        >
          <ExportButton />
        </Section>

        <Section
          title="Delete account"
          tone="danger"
          description="Permanently delete your account and everything in it. This can't be undone."
        >
          <DeleteAccountDialog />
        </Section>
      </div>
    )
  }

  return (
    <>
      <PageHeader title="Settings" description="Account, review preferences and your data." />
      {body}
    </>
  )
}
