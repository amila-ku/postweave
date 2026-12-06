'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { useCurrentUser } from '@/hooks/use-auth';

const IANA_TIMEZONES = [
  'UTC',
  'America/Los_Angeles',
  'America/Denver',
  'America/Chicago',
  'America/New_York',
  'Europe/London',
  'Europe/Paris',
  'Europe/Berlin',
  'Asia/Dubai',
  'Asia/Kolkata',
  'Asia/Colombo',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Australia/Sydney',
] as const;

const workspaceSchema = z.object({
  name: z.string().min(1, 'Workspace name is required.'),
  default_timezone: z.enum(IANA_TIMEZONES),
});

type WorkspaceFormValues = z.infer<typeof workspaceSchema>;

/**
 * Workspace settings: name + default IANA timezone + read-only members
 * table. PATCH endpoint is not in the foundation, so submit is disabled
 * with an explanatory tooltip (CLAUDE.md §18, ADR-008).
 */
export default function WorkspaceSettingsPage(): JSX.Element {
  const { data: user, isLoading } = useCurrentUser();

  const { register, formState: { errors } } = useForm<WorkspaceFormValues>({
    resolver: zodResolver(workspaceSchema),
    defaultValues: {
      name: 'My Workspace',
      default_timezone: 'UTC',
    },
  });

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Workspace settings"
        description="Manage workspace identity, default timezone, and members."
      />

      <section className="flex flex-col gap-4 rounded-lg border border-border bg-background p-6">
        <h2 className="text-sm font-medium text-foreground">General</h2>

        <form className="flex flex-col gap-4" noValidate>
          <div className="flex flex-col gap-1">
            <label htmlFor="ws-name" className="text-sm font-medium text-foreground">
              Workspace name
            </label>
            <Input
              id="ws-name"
              aria-invalid={Boolean(errors.name)}
              {...register('name')}
            />
            {errors.name ? (
              <p className="text-xs text-red-600">{errors.name.message}</p>
            ) : null}
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="ws-tz"
              className="text-sm font-medium text-foreground"
            >
              Default timezone
            </label>
            <select
              id="ws-tz"
              className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1"
              {...register('default_timezone')}
            >
              {IANA_TIMEZONES.map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
            <p className="text-xs text-muted-foreground">
              All scheduled times are stored in UTC and displayed in this timezone (ADR-008).
            </p>
          </div>

          <div>
            <Button
              type="button"
              disabled
              title="Workspace update endpoint is not yet available in this build."
            >
              Save changes
            </Button>
          </div>
        </form>
      </section>

      <section className="flex flex-col gap-4 rounded-lg border border-border bg-background p-6">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-medium text-foreground">Members</h2>
          <Button variant="outline" size="sm" disabled title="Coming soon">
            Invite member
          </Button>
        </div>
        {isLoading ? (
          <Skeleton className="h-16 w-full" />
        ) : (
          <table className="w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b border-border">
                <th className="py-2 text-left font-medium">Name</th>
                <th className="py-2 text-left font-medium">Email</th>
                <th className="py-2 text-left font-medium">Role</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-border last:border-0">
                <td className="py-2 text-foreground">{user?.full_name ?? '—'}</td>
                <td className="py-2 text-muted-foreground">{user?.email ?? '—'}</td>
                <td className="py-2 text-muted-foreground">Owner</td>
              </tr>
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
