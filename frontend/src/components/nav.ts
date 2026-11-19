import {
  ChartLine,
  Layers,
  Lightbulb,
  Library,
  type LucideIcon,
  MessagesSquare,
  Settings,
  Sun,
  Waypoints,
} from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  /** Shown in the mobile bottom bar; the rest live under "More". */
  primaryOnMobile: boolean
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/', label: 'Today', icon: Sun, primaryOnMobile: true },
  { to: '/library', label: 'Library', icon: Library, primaryOnMobile: true },
  { to: '/review', label: 'Review', icon: Layers, primaryOnMobile: true },
  { to: '/tutor', label: 'Tutor', icon: MessagesSquare, primaryOnMobile: true },
  { to: '/concepts', label: 'Concepts', icon: Lightbulb, primaryOnMobile: false },
  { to: '/map', label: 'Map', icon: Waypoints, primaryOnMobile: false },
  { to: '/reports', label: 'Reports', icon: ChartLine, primaryOnMobile: false },
  { to: '/settings', label: 'Settings', icon: Settings, primaryOnMobile: false },
]

export function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.to === '/') return pathname === '/'
  return pathname === item.to || pathname.startsWith(`${item.to}/`)
}
