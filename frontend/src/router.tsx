import { createBrowserRouter, type RouteObject } from 'react-router'

import { AppShell } from '@/components/AppShell'
import { NotFoundPage } from '@/components/NotFoundPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { LibraryPage } from '@/features/library/LibraryPage'
import { SourceDetailPage } from '@/features/library/SourceDetailPage'
import { MapPage } from '@/features/map/MapPage'
import { ReportsPage } from '@/features/reports/ReportsPage'
import { ReviewPage } from '@/features/review/ReviewPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { TodayPage } from '@/features/today/TodayPage'
import { TutorPage } from '@/features/tutor/TutorPage'

// Everything except /login sits behind <RequireAuth> (ARCHITECTURE §8).
export const routes: RouteObject[] = [
  { path: 'login', element: <LoginPage /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <TodayPage /> },
      { path: 'library', element: <LibraryPage /> },
      { path: 'library/:id', element: <SourceDetailPage /> },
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
