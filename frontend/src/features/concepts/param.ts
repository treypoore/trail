import { useSearchParams } from 'react-router'

export const CONCEPT_PARAM = 'concept'

/** Opens/closes the drawer by writing `?concept=<id>` (replace on close so Back isn't trapped). */
export function useConceptParam() {
  const [params, setParams] = useSearchParams()
  const id = params.get(CONCEPT_PARAM)
  const open = (next: string, replace = false) =>
    setParams(
      (prev) => {
        const p = new URLSearchParams(prev)
        p.set(CONCEPT_PARAM, next)
        return p
      },
      { replace },
    )
  const close = () =>
    setParams(
      (prev) => {
        const p = new URLSearchParams(prev)
        p.delete(CONCEPT_PARAM)
        return p
      },
      { replace: true },
    )
  return { id, open, close }
}

const IMPORTANCE_LABELS: Record<number, string> = {
  1: 'Minor',
  2: 'Supporting',
  3: 'Relevant',
  4: 'Important',
  5: 'Core',
}

export function importanceLabel(importance: number): string {
  return `${IMPORTANCE_LABELS[importance] ?? 'Relevant'} (${importance} of 5)`
}
