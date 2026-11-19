import { createBrowserRouter, type RouteObject } from 'react-router'

import { AppShell } from '@/components/AppShell'
import { NotFoundPage } from '@/components/NotFoundPage'
import { LibraryPage } from '@/features/library/LibraryPage'
import { MapPage } from '@/features/map/MapPage'
import { ReportsPage } from '@/features/reports/ReportsPage'
import { ReviewPage } from '@/features/review/ReviewPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { TodayPage } from '@/features/today/TodayPage'
import { TutorPage } from '@/features/tutor/TutorPage'

// Phase 1 adds /login and wraps the shell in <RequireAuth> (ARCHITECTURE §8).
export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <TodayPage /> },
      { path: 'library', element: <LibraryPage /> },
      { path: 'review', element: <ReviewPage /> },
      { path: 'tutor', element: <TutorPage /> },
      { path: 'map', element: <MapPage /> },
      { path: 'reports', element: <ReportsPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
