import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { STATUS_LABELS } from '@/features/sources/status'
import { StatusChip } from '@/features/sources/StatusChip'
import type { SourceStatus } from '@/features/sources/types'

const ALL = Object.keys(STATUS_LABELS) as SourceStatus[]

describe('StatusChip', () => {
  it.each(ALL)('renders a text label and a decorative icon for %s', (status) => {
    const { container } = render(<StatusChip status={status} />)
    const chip = container.querySelector(`[data-status="${status}"]`)!
    expect(chip).toHaveTextContent(`Status: ${STATUS_LABELS[status]}`)
    const icon = chip.querySelector('svg')!
    expect(icon).toHaveAttribute('aria-hidden', 'true')
  })

  it('uses friendly labels from the PRD', () => {
    expect(STATUS_LABELS.extracting).toBe('Reading')
    expect(STATUS_LABELS.chunking).toBe('Splitting')
    expect(STATUS_LABELS.mapping).toBe('Finding concepts')
    expect(STATUS_LABELS.generating_cards).toBe('Writing questions')
    expect(STATUS_LABELS.needs_input).toBe('Needs your input')
  })

  it('announces changes politely and updates in place', () => {
    const { container, rerender } = render(<StatusChip status="embedding" />)
    const chip = container.firstElementChild!
    expect(chip).toHaveAttribute('aria-live', 'polite')
    expect(chip).toHaveAttribute('data-in-progress', 'true')
    rerender(<StatusChip status="ready" />)
    expect(container.firstElementChild).toBe(chip)
    expect(screen.getByText('Ready')).toBeInTheDocument()
    expect(chip).not.toHaveAttribute('data-in-progress')
  })

  it('can opt out of live announcements', () => {
    const { container } = render(<StatusChip status="ready" live={false} />)
    expect(container.firstElementChild).not.toHaveAttribute('aria-live')
  })
})
