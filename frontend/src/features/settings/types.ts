/**
 * TODO(gen:api): temporary hand-written shapes for the `/me` endpoints while the backend lands.
 * Replace with `components['schemas'][...]` from `src/api/schema.d.ts` after `npm run gen:api`
 * and delete this file. Field names follow ARCHITECTURE §4 `app.users`.
 */
export interface MeOut {
  id: string
  email: string
  timezone: string
  daily_new_card_limit: number
  desired_retention: number
  created_at: string
}

export type MeUpdate = Partial<
  Pick<MeOut, 'timezone' | 'daily_new_card_limit' | 'desired_retention'>
>

export interface DeleteMeIn {
  confirm: 'DELETE'
}
