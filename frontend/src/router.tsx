import { createBrowserRouter, type RouteObject } from 'react-router'

import { AppShell } from '@/components/AppShell'
import { NotFoundPage } from '@/components/NotFoundPage'
import { RouteErrorPage } from '@/components/RouteErrorPage'
import { AuthCallbackPage } from '@/features/auth/AuthCallbackPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { ConceptsPage } from '@/features/concepts/ConceptsPage'
import { LibraryPage } from '@/features/library/LibraryPage'
import { SourceDetailPage } from '@/features/library/SourceDetailPage'
import { MapPage } from '@/features/map/MapPage'
import { ReportsPage } from '@/features/reports/ReportsPage'
import { ReviewPage } from '@/features/review/ReviewPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { TodayPage } from '@/features/today/TodayPage'
import { ThreadPage } from '@/features/tutor/ThreadPage'
import { TutorPage } from '@/features/tutor/TutorPage'

// Everything except /login and /auth/callback sits behind <RequireAuth> (ARCHITECTURE §8).
export const routes: RouteObject[] = [
  { path: 'login', element: <LoginPage />, errorElement: <RouteErrorPage /> },
  // Public: magic-link / OAuth redirects land here (must be in Supabase's Redirect URLs).
  { path: 'auth/callback', element: <AuthCallbackPage />, errorElement: <RouteErrorPage /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    errorElement: <RouteErrorPage />,
    children: [
      {
        // Pathless wrapper: an error inside a screen keeps the nav (AppShell) on screen.
        errorElement: <RouteErrorPage />,
        children: [
          { index: true, element: <TodayPage /> },
          { path: 'library', element: <LibraryPage /> },
          { path: 'library/:id', element: <SourceDetailPage /> },
          { path: 'concepts', element: <ConceptsPage /> },
          { path: 'review', element: <ReviewPage /> },
          { path: 'tutor', element: <TutorPage /> },
          { path: 'tutor/:threadId', element: <ThreadPage /> },
          { path: 'map', element: <MapPage /> },
          { path: 'reports', element: <ReportsPage /> },
          { path: 'settings', element: <SettingsPage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
