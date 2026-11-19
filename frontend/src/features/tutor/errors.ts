import { ApiError } from '@/lib/api'

export interface TutorFailure {
  message: string
  /** A 429 is not retryable today; everything else is. */
  retryable: boolean
}

/** Friendly copy only; the server's message is never shown raw. */
export function tutorFailure(error: unknown): TutorFailure {
  if (error instanceof ApiError) {
    if (error.status === 429 || error.code === 'rate_limited') {
      return {
        message: "You've reached today's tutor limit. It resets tomorrow.",
        retryable: false,
      }
    }
    if (error.status === 503 || error.code === 'ai_unavailable') {
      return {
        message: 'The tutor is unavailable right now. Try again in a little while.',
        retryable: true,
      }
    }
    if (error.status === 0) {
      return {
        message: "Couldn't reach Trail. Check your connection and try again.",
        retryable: true,
      }
    }
    if (error.status === 404) {
      return { message: 'This conversation no longer exists.', retryable: false }
    }
    if (error.status === 422) {
      return {
        message: "That question couldn't be sent. Keep it between 1 and 1,000 characters.",
        retryable: false,
      }
    }
  }
  return { message: 'Something went wrong sending that. Try again.', retryable: true }
}
