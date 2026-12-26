'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { useEffect, useMemo } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { useCurrentUser } from '@/hooks/use-auth';
import {
  changedWorkspaceFields,
  useCurrentWorkspace,
  useUpdateWorkspace,
} from '@/hooks/use-workspace';

/** Shown when the browser can't list every IANA zone. */
const COMMON_TIMEZONES = [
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

/** Every IANA zone the browser knows, plus `current` if it isn't listed. */
function timezoneOptions(current: string | undefined): string[] {
  const all: string[] =
    typeof Intl.supportedValuesOf === 'function'
      ? Intl.supportedValuesOf('timeZone')
      : [...COMMON_TIMEZONES];
  const zones = all.includes('UTC') ? all : ['UTC', ...all];
  return current && !zones.includes(current) ? [current, ...zones] : zones;
}

const workspaceSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Workspace name is required.')
    .max(120, 'Workspace name must be at most 120 characters.'),
  default_timezone: z.string().min(1),
});

type WorkspaceFormValues = z.infer<typeof workspaceSchema>;

const ROLE_LABELS = {
  OWNER: 'Owner',
  EDITOR: 'Editor',
  VIEWER: 'Viewer',
} as const;

/**
 * Workspace settings: name + default IANA timezone + read-only members
 * table (CLAUDE.md §18, ADR-008). Loads the active workspace and saves
 * with `PATCH /workspaces/current`; only the owner can save.
 */
export default function WorkspaceSettingsPage(): JSX.Element {
  const { data: user, isLoading } = useCurrentUser();
  const workspace = useCurrentWorkspace();
  const update = useUpdateWorkspace();
  const isOwner = workspace.data?.role === 'OWNER';
  const canEdit = isOwner && !update.isPending;
  const zones = useMemo(
    () => timezoneOptions(workspace.data?.default_timezone),
    [workspace.data?.default_timezone],
  );

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isDirty },
  } = useForm<WorkspaceFormValues>({
    resolver: zodResolver(workspaceSchema),
    defaultValues: { name: '', default_timezone: 'UTC' },
  });

  // Fill the form with the saved values when they load, after a save, and on
  // background refetches. `keepDirtyValues` keeps any field the user has
  // edited, so a refetch never throws away unsaved input.
  useEffect(() => {
    if (workspace.data) {
      reset(
        {
          name: workspace.data.name,
          default_timezone: workspace.data.default_timezone,
        },
        { keepDirtyValues: true },
      );
    }
  }, [workspace.data, reset]);

  const onSubmit = handleSubmit((values) => {
    if (!workspace.data) return;
    const changes = changedWorkspaceFields(workspace.data, values);
    if (Object.keys(changes).length === 0) {
      // e.g. only whitespace was added to the name: nothing to save.
      reset({
        name: workspace.data.name,
        default_timezone: workspace.data.default_timezone,
      });
      return;
    }
    update.mutate(changes);
  });

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Workspace settings"
        description="Manage workspace identity, default timezone, and members."
      />

      <section className="flex flex-col gap-4 rounded-lg border border-border bg-background p-6">
        <h2 className="text-sm font-medium text-foreground">General</h2>

        {workspace.isLoading ? (
          <Skeleton className="h-40 w-full" />
        ) : workspace.isError ? (
          <p role="alert" className="text-sm text-red-600">
            Couldn't load workspace settings: {workspace.error.message}
          </p>
        ) : (
          <form className="flex flex-col gap-4" noValidate onSubmit={onSubmit}>
            <div className="flex flex-col gap-1">
              <label
                htmlFor="ws-name"
                className="text-sm font-medium text-foreground"
              >
                Workspace name
              </label>
              <Input
                id="ws-name"
                aria-invalid={Boolean(errors.name)}
                disabled={!canEdit}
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
                className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50"
                disabled={!canEdit}
                {...register('default_timezone')}
              >
                {zones.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
              </select>
              <p className="text-xs text-muted-foreground">
                All scheduled times are stored in UTC and displayed in this
                timezone (ADR-008).
              </p>
            </div>

            <div className="flex items-center gap-3">
              <Button
                type="submit"
                disabled={!isOwner || !isDirty || update.isPending}
              >
                {update.isPending ? 'Saving…' : 'Save changes'}
              </Button>
              {!isOwner ? (
                <p className="text-xs text-muted-foreground">
                  Only the workspace owner can change these settings.
                </p>
              ) : update.isError ? (
                <p role="alert" className="text-xs text-red-600">
                  {update.error.message}
                </p>
              ) : update.isSuccess && !isDirty ? (
                <p role="status" className="text-xs text-muted-foreground">
                  Saved.
                </p>
              ) : null}
            </div>
          </form>
        )}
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
                <td className="py-2 text-foreground">
                  {user?.full_name ?? '—'}
                </td>
                <td className="py-2 text-muted-foreground">
                  {user?.email ?? '—'}
                </td>
                <td className="py-2 text-muted-foreground">
                  {workspace.data ? ROLE_LABELS[workspace.data.role] : '—'}
                </td>
              </tr>
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
