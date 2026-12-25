'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  BarChart3,
  CalendarDays,
  ListOrdered,
  LogOut,
  MessageSquarePlus,
  Plug,
  Settings,
  type LucideIcon,
} from 'lucide-react';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { useCurrentUser, useLogout } from '@/hooks/use-auth';

interface NavItem {
  label: string;
  href: string;
  icon: LucideIcon;
}

// CLAUDE.md §18.1 — Compose · Calendar · Queue · Analytics · Channels · Settings
const NAV_ITEMS: NavItem[] = [
  { label: 'Compose', href: '/compose', icon: MessageSquarePlus },
  { label: 'Calendar', href: '/calendar', icon: CalendarDays },
  { label: 'Queue', href: '/queue', icon: ListOrdered },
  { label: 'Analytics', href: '/analytics', icon: BarChart3 },
  { label: 'Channels', href: '/channels', icon: Plug },
  { label: 'Settings', href: '/settings', icon: Settings },
];

/**
 * Primary application sidebar (240px). Renders the wordmark on top, primary
 * navigation in the middle, and the user menu at the bottom (CLAUDE.md §6, §18.1).
 */
export function Sidebar(): JSX.Element {
  const pathname = usePathname();
  const router = useRouter();
  const { data: user } = useCurrentUser();
  const logout = useLogout();

  const initials = (user?.full_name || user?.email || '?')
    .split(/\s+/)
    .map((p) => p[0])
    .filter(Boolean)
    .slice(0, 2)
    .join('')
    .toUpperCase();

  const handleLogout = (): void => {
    logout.mutate(undefined, {
      onSuccess: () => {
        router.push('/login');
      },
    });
  };

  return (
    <aside
      aria-label="Primary"
      className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-border bg-background"
    >
      <div className="flex h-14 items-center px-4">
        <Link
          href={'/compose' as never}
          className="text-lg font-medium tracking-tight text-foreground"
        >
          Postweave
        </Link>
      </div>

      <nav aria-label="Sections" className="flex-1 overflow-y-auto px-2 py-2">
        <ul className="flex flex-col gap-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname?.startsWith(`${item.href}/`);
            return (
              <li key={item.href}>
                <Link
                  href={item.href as never}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
                    active
                      ? 'bg-brand-50 text-brand-800'
                      : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                  )}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  {item.label}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="border-t border-border p-3">
        <div className="flex items-center gap-2">
          <Avatar className="h-8 w-8">
            {user?.avatar_url ? (
              <AvatarImage src={user.avatar_url} alt={user.full_name || user.email} />
            ) : null}
            <AvatarFallback>{initials}</AvatarFallback>
          </Avatar>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-foreground">
              {user?.full_name ?? 'Account'}
            </p>
            <p className="truncate text-xs text-muted-foreground">{user?.email ?? ''}</p>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={handleLogout}
            aria-label="Log out"
            disabled={logout.isPending}
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
        {logout.isError ? (
          <p role="alert" className="mt-2 px-2 text-xs text-red-600">
            Couldn&apos;t log out. Check your connection and try again.
          </p>
        ) : null}
      </div>
    </aside>
  );
}
