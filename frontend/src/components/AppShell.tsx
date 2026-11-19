import { Ellipsis, LogOut, Route } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'

import { isNavItemActive, NAV_ITEMS, type NavItem } from '@/components/nav'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'
import { useAuth } from '@/features/auth/auth-context'
import { useSignOut } from '@/features/auth/useSignOut'
import { cn } from '@/lib/utils'

const MOBILE_PRIMARY = NAV_ITEMS.filter((item) => item.primaryOnMobile)
const MOBILE_MORE = NAV_ITEMS.filter((item) => !item.primaryOnMobile)

function Brand() {
  return (
    <Link
      to="/"
      className="flex items-center gap-2 rounded-md text-base font-semibold tracking-tight focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      <span className="grid size-7 place-items-center rounded-md bg-primary text-primary-foreground">
        <Route className="size-4" aria-hidden="true" />
      </span>
      Trail
    </Link>
  )
}

function SignOutButton({ className }: { className?: string }) {
  const signOut = useSignOut()
  const [pending, setPending] = useState(false)
  return (
    <button
      type="button"
      disabled={pending}
      onClick={() => {
        setPending(true)
        void signOut().finally(() => setPending(false))
      }}
      className={cn(
        'flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors',
        'hover:bg-sidebar-accent/60 hover:text-foreground disabled:opacity-60',
        'focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none',
        className,
      )}
    >
      <LogOut className="size-4" aria-hidden="true" />
      {pending ? 'Signing out…' : 'Sign out'}
    </button>
  )
}

function SignedInAs() {
  const { session } = useAuth()
  const email = session?.user.email
  if (!email) return null
  return (
    <p className="truncate px-3 pt-1 pb-2 text-xs text-muted-foreground" title={email}>
      Signed in as <span className="font-medium text-foreground">{email}</span>
    </p>
  )
}

function SidebarLink({ item }: { item: NavItem }) {
  const Icon = item.icon
  return (
    <NavLink
      to={item.to}
      end={item.to === '/'}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
          'focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none',
          isActive
            ? 'bg-sidebar-accent text-sidebar-accent-foreground'
            : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground',
        )
      }
    >
      <Icon className="size-4" aria-hidden="true" />
      {item.label}
    </NavLink>
  )
}

const tabClass = (active: boolean) =>
  cn(
    'flex min-h-14 flex-1 flex-col items-center justify-center gap-1 rounded-md text-[11px] font-medium',
    'focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none',
    // Active state uses a top bar and heavier weight as well as color (never color alone).
    'relative before:absolute before:top-0 before:h-0.5 before:w-8 before:rounded-full',
    active
      ? 'font-semibold text-primary before:bg-primary'
      : 'text-muted-foreground hover:text-foreground before:bg-transparent',
  )

function MobileTabBar() {
  const { pathname } = useLocation()
  const [moreOpen, setMoreOpen] = useState(false)
  const moreActive = MOBILE_MORE.some((item) => isNavItemActive(item, pathname))

  return (
    <nav
      aria-label="Primary"
      className="fixed inset-x-0 bottom-0 z-40 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
    >
      <ul className="mx-auto flex max-w-md items-stretch px-2">
        {MOBILE_PRIMARY.map((item) => {
          const Icon = item.icon
          return (
            <li key={item.to} className="flex flex-1">
              <NavLink
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) => tabClass(isActive)}
              >
                <Icon className="size-5" aria-hidden="true" />
                {item.label}
              </NavLink>
            </li>
          )
        })}
        <li className="flex flex-1">
          <Sheet open={moreOpen} onOpenChange={setMoreOpen}>
            <SheetTrigger
              className={tabClass(moreActive)}
              aria-current={moreActive ? 'page' : undefined}
            >
              <Ellipsis className="size-5" aria-hidden="true" />
              More
            </SheetTrigger>
            <SheetContent
              side="bottom"
              className="rounded-t-xl pb-[calc(env(safe-area-inset-bottom)+1rem)]"
            >
              <SheetHeader>
                <SheetTitle>More</SheetTitle>
                <SheetDescription className="sr-only">Other sections of Trail</SheetDescription>
              </SheetHeader>
              <ul className="grid gap-1 px-4">
                {MOBILE_MORE.map((item) => (
                  <li key={item.to} onClick={() => setMoreOpen(false)}>
                    <SidebarLink item={item} />
                  </li>
                ))}
                <li className="mt-2 border-t pt-2">
                  <SignedInAs />
                  <SignOutButton />
                </li>
              </ul>
            </SheetContent>
          </Sheet>
        </li>
      </ul>
    </nav>
  )
}

export function AppShell() {
  return (
    <div className="min-h-dvh bg-background">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 hidden w-60 flex-col border-r bg-sidebar px-4 py-6 md:flex">
        <div className="px-2">
          <Brand />
        </div>
        <nav aria-label="Primary" className="mt-8 flex flex-1 flex-col">
          <ul className="grid gap-1">
            {NAV_ITEMS.filter((item) => item.to !== '/settings').map((item) => (
              <li key={item.to}>
                <SidebarLink item={item} />
              </li>
            ))}
          </ul>
          <ul className="mt-auto grid gap-1 border-t pt-4">
            {NAV_ITEMS.filter((item) => item.to === '/settings').map((item) => (
              <li key={item.to}>
                <SidebarLink item={item} />
              </li>
            ))}
            <li>
              <SignOutButton />
            </li>
            <li>
              <SignedInAs />
            </li>
          </ul>
        </nav>
      </aside>

      {/* Mobile header */}
      <header className="sticky top-0 z-30 flex h-14 items-center border-b bg-background/95 px-4 backdrop-blur md:hidden">
        <Brand />
      </header>

      <main id="main" tabIndex={-1} className="pb-24 outline-none md:pb-0 md:pl-60">
        <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6 md:px-10 md:py-10">
          <Outlet />
        </div>
      </main>

      <MobileTabBar />
    </div>
  )
}
