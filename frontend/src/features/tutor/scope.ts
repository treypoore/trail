import type { TutorScope } from './types'

/** Parses `?scope=source:<id>` / `concept:<id>` / `all`; anything else falls back to all sources. */
export function parseScope(value: string | null): TutorScope {
  if (value) {
    const i = value.indexOf(':')
    if (i > 0) {
      const type = value.slice(0, i)
      const id = value.slice(i + 1)
      if (id && (type === 'source' || type === 'concept')) return { type, id }
    }
  }
  return { type: 'all' }
}

export function scopeParam(scope: TutorScope): string {
  return scope.type === 'all' ? 'all' : `${scope.type}:${scope.id}`
}

export function scopeKind(scope: TutorScope): string {
  if (scope.type === 'source') return 'One source'
  if (scope.type === 'concept') return 'One concept'
  return 'All my sources'
}
