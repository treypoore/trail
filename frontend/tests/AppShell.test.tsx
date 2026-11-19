import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { NAV_ITEMS, isNavItemActive } from '@/components/nav'

import { jsonResponse, mockFetch, OK_ANY, renderApp } from './test-utils'

const LABELS = ['Today', 'Library', 'Review', 'Tutor', 'Map', 'Reports', 'Settings']

describe('isNavItemActive', () => {
  const today = NAV_ITEMS[0]!
  const library = NAV_ITEMS[1]!

  it('matches Today only on the root path', () => {
    expect(isNavItemActive(today, '/')).toBe(true)
    expect(isNavItemActive(today, '/library')).toBe(false)
  })

  it('matches nested routes but not prefixes of other words', () => {
    expect(isNavItemActive(library, '/library/abc')).toBe(true)
    expect(isNavItemActive(library, '/libraryx')).toBe(false)
  })
})

describe('AppShell', () => {
  it('lists every section in the desktop sidebar', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    renderApp('/')

    const [sidebar] = await screen.findAllByRole('navigation', { name: 'Primary' })
    for (const label of LABELS) {
      expect(within(sidebar!).getByRole('link', { name: label })).toBeInTheDocument()
    }
  })

  it('marks the current section with aria-current and navigates', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const user = userEvent.setup()
    const { router } = renderApp('/')

    const [sidebar] = await screen.findAllByRole('navigation', { name: 'Primary' })
    expect(within(sidebar!).getByRole('link', { name: 'Today' })).toHaveAttribute(
      'aria-current',
      'page',
    )

    await user.click(within(sidebar!).getByRole('link', { name: 'Library' }))

    expect(router.state.location.pathname).toBe('/library')
    expect(screen.getByRole('heading', { level: 1, name: 'Library' })).toBeInTheDocument()
    expect(within(sidebar!).getByRole('link', { name: 'Library' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('puts Map, Reports and Settings under More on mobile', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    const user = userEvent.setup()
    const { router } = renderApp('/')

    const mobileNav = (await screen.findAllByRole('navigation', { name: 'Primary' }))[1]!
    expect(within(mobileNav).queryByRole('link', { name: 'Map' })).not.toBeInTheDocument()

    await user.click(within(mobileNav).getByRole('button', { name: 'More' }))
    const sheet = await screen.findByRole('dialog', { name: 'More' })
    await user.click(within(sheet).getByRole('link', { name: 'Map' }))

    expect(router.state.location.pathname).toBe('/map')
    expect(screen.queryByRole('dialog', { name: 'More' })).not.toBeInTheDocument()
  })

  it('shows a not-found page for unknown routes', async () => {
    mockFetch().mockImplementation(async () => jsonResponse(OK_ANY))
    renderApp('/nope')
    expect(await screen.findByText('Page not found')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to Today' })).toHaveAttribute('href', '/')
  })
})
