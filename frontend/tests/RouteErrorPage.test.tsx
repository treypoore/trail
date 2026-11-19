import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { RouteErrorPage } from '@/components/RouteErrorPage'
import { routes } from '@/router'

function Boom(): never {
  throw new Error('secret internal detail')
}

describe('RouteErrorPage (BUG-029)', () => {
  afterEach(() => vi.restoreAllMocks())

  it('replaces a crashing screen with a friendly, detail-free error and recovery actions', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    const router = createMemoryRouter([
      { path: '/', element: <Boom />, errorElement: <RouteErrorPage /> },
    ])
    render(<RouterProvider router={router} />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong on this page')
    expect(screen.getByRole('button', { name: /try again/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /back to today/i })).toHaveAttribute('href', '/')
    expect(screen.queryByText(/secret internal detail/)).not.toBeInTheDocument()
  })

  it('is wired on every top-level route and on the in-shell wrapper', () => {
    for (const route of routes) {
      expect(route.errorElement).toBeTruthy()
    }
    const shell = routes.find((r) => r.children)
    expect(shell?.children?.[0]?.errorElement).toBeTruthy()
  })
})
