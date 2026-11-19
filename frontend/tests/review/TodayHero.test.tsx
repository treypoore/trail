import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { page } from '../sources/fixtures'
import { jsonResponse, renderApp, routeFetch } from '../test-utils'
import { makeStats } from './fixtures'

import type { ReviewStats } from '@/features/review/types'

function setup(stats: () => Response) {
  routeFetch({
    'GET /healthz': () => jsonResponse({ status: 'ok' }),
    'GET /api/v1/sources': () => jsonResponse(page([])),
    'GET /api/v1/review/stats': stats,
  })
  renderApp('/')
}

describe('Today hero', () => {
  it('shows due, new, streak dots and a Start review link', async () => {
    setup(() => jsonResponse(makeStats()))
    expect(await screen.findByText('cards due')).toBeVisible()
    expect(screen.getByText(/3 new cards ready/)).toBeVisible()
    expect(screen.getByRole('list', { name: 'Reviewed on 3 of the last 7 days' })).toBeVisible()
    expect(screen.getByRole('link', { name: /start review/i })).toHaveAttribute('href', '/review')
  })

  it('disables Start review with a friendly message when nothing is due', async () => {
    setup(() => jsonResponse(makeStats({ due_today: 0, new_available: 0 } as Partial<ReviewStats>)))
    expect(await screen.findByText(/all caught up/i)).toBeVisible()
    expect(screen.getByRole('button', { name: /start review/i })).toBeDisabled()
    expect(screen.queryByRole('link', { name: /start review/i })).not.toBeInTheDocument()
  })

  it('shows a loading state, then an error with retry', async () => {
    setup(() => jsonResponse({ error: { code: 'x', message: 'y' } }, 500))
    expect(await screen.findByText(/couldn't load today's reviews/i)).toBeVisible()
    expect(screen.getByRole('button', { name: /try again/i })).toBeVisible()
  })
})
