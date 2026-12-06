'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { PageHeader } from '@/components/layout/PageHeader';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { useCurrentUser } from '@/hooks/use-auth';

const profileSchema = z.object({
  full_name: z.string().min(1, 'Tell us what to call you.'),
  email: z.string().email(),
});

const passwordSchema = z
  .object({
    current_password: z.string().min(1, 'Current password is required.'),
    new_password: z.string().min(8, 'Password must be at least 8 characters.'),
    confirm_password: z.string(),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    message: 'New passwords do not match.',
    path: ['confirm_password'],
  });

type ProfileFormValues = z.infer<typeof profileSchema>;
type PasswordFormValues = z.infer<typeof passwordSchema>;

/**
 * Account profile page. Email is read-only; password change form is disabled
 * with a "Coming soon" tooltip until the backend endpoint exists
 * (CLAUDE.md §18).
 */
export default function AccountSettingsPage(): JSX.Element {
  const { data: user, isLoading } = useCurrentUser();

  const profileForm = useForm<ProfileFormValues>({
    resolver: zodResolver(profileSchema),
    values: {
      full_name: user?.full_name ?? '',
      email: user?.email ?? '',
    },
  });

  const passwordForm = useForm<PasswordFormValues>({
    resolver: zodResolver(passwordSchema),
    defaultValues: {
      current_password: '',
      new_password: '',
      confirm_password: '',
    },
  });

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Account"
        description="Profile, sign-in, and security settings."
        breadcrumbs={[
          { label: 'Settings', href: '/settings' },
          { label: 'Account' },
        ]}
      />

      <section className="flex flex-col gap-4 rounded-lg border border-border bg-background p-6">
        <h2 className="text-sm font-medium text-foreground">Profile</h2>
        {isLoading ? (
          <Skeleton className="h-32 w-full" />
        ) : (
          <form className="flex flex-col gap-4" noValidate>
            <div className="flex flex-col gap-1">
              <label
                htmlFor="profile-name"
                className="text-sm font-medium text-foreground"
              >
                Full name
              </label>
              <Input
                id="profile-name"
                aria-invalid={Boolean(profileForm.formState.errors.full_name)}
                {...profileForm.register('full_name')}
              />
            </div>
            <div className="flex flex-col gap-1">
              <label
                htmlFor="profile-email"
                className="text-sm font-medium text-foreground"
              >
                Email
              </label>
              <Input
                id="profile-email"
                type="email"
                readOnly
                disabled
                {...profileForm.register('email')}
              />
              <p className="text-xs text-muted-foreground">
                Contact support to change your sign-in email.
              </p>
            </div>
            <div>
              <Button type="button" disabled title="Coming soon">
                Save profile
              </Button>
            </div>
          </form>
        )}
      </section>

      <section className="flex flex-col gap-4 rounded-lg border border-border bg-background p-6">
        <h2 className="text-sm font-medium text-foreground">Change password</h2>
        <form className="flex flex-col gap-4" noValidate>
          <div className="flex flex-col gap-1">
            <label
              htmlFor="pw-current"
              className="text-sm font-medium text-foreground"
            >
              Current password
            </label>
            <Input
              id="pw-current"
              type="password"
              autoComplete="current-password"
              {...passwordForm.register('current_password')}
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="pw-new" className="text-sm font-medium text-foreground">
              New password
            </label>
            <Input
              id="pw-new"
              type="password"
              autoComplete="new-password"
              {...passwordForm.register('new_password')}
            />
            {passwordForm.formState.errors.new_password ? (
              <p className="text-xs text-red-600">
                {passwordForm.formState.errors.new_password.message}
              </p>
            ) : null}
          </div>
          <div className="flex flex-col gap-1">
            <label
              htmlFor="pw-confirm"
              className="text-sm font-medium text-foreground"
            >
              Confirm new password
            </label>
            <Input
              id="pw-confirm"
              type="password"
              autoComplete="new-password"
              {...passwordForm.register('confirm_password')}
            />
            {passwordForm.formState.errors.confirm_password ? (
              <p className="text-xs text-red-600">
                {passwordForm.formState.errors.confirm_password.message}
              </p>
            ) : null}
          </div>
          <div>
            <Button type="button" disabled title="Coming soon">
              Update password
            </Button>
          </div>
        </form>
      </section>
    </div>
  );
}
