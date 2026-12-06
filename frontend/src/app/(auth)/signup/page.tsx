'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useSignup } from '@/hooks/use-auth';
import { ApiError } from '@/lib/api';

const signupSchema = z.object({
  full_name: z.string().min(1, 'Tell us what to call you.'),
  email: z.string().email('Enter a valid email address.'),
  password: z
    .string()
    .min(8, 'Password must be at least 8 characters.')
    .max(128, 'Password is too long.'),
});

type SignupFormValues = z.infer<typeof signupSchema>;

/**
 * Email + password + full_name registration page. POSTs to /auth/signup and
 * routes to /compose on success (CLAUDE.md §18).
 */
export default function SignupPage(): JSX.Element {
  const router = useRouter();
  const signup = useSignup();

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignupFormValues>({
    resolver: zodResolver(signupSchema),
    defaultValues: { full_name: '', email: '', password: '' },
  });

  const onSubmit = handleSubmit((values) => {
    signup.mutate(values, {
      onSuccess: () => {
        router.push('/compose');
      },
    });
  });

  const apiMessage =
    signup.error instanceof ApiError
      ? signup.error.problem.detail || signup.error.problem.title
      : signup.error?.message;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1 text-center">
        <h1 className="text-xl font-medium text-foreground">Create your account</h1>
        <p className="text-sm text-muted-foreground">
          Start scheduling across Instagram, Facebook, TikTok and X.
        </p>
      </div>

      <form className="flex flex-col gap-4" onSubmit={onSubmit} noValidate>
        <div className="flex flex-col gap-1">
          <label htmlFor="full_name" className="text-sm font-medium text-foreground">
            Full name
          </label>
          <Input
            id="full_name"
            autoComplete="name"
            aria-invalid={Boolean(errors.full_name)}
            {...register('full_name')}
          />
          {errors.full_name ? (
            <p className="text-xs text-red-600">{errors.full_name.message}</p>
          ) : null}
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor="email" className="text-sm font-medium text-foreground">
            Email
          </label>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            aria-invalid={Boolean(errors.email)}
            {...register('email')}
          />
          {errors.email ? (
            <p className="text-xs text-red-600">{errors.email.message}</p>
          ) : null}
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor="password" className="text-sm font-medium text-foreground">
            Password
          </label>
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            aria-invalid={Boolean(errors.password)}
            {...register('password')}
          />
          {errors.password ? (
            <p className="text-xs text-red-600">{errors.password.message}</p>
          ) : null}
        </div>

        {apiMessage ? (
          <p role="alert" className="text-sm text-red-600">
            {apiMessage}
          </p>
        ) : null}

        <Button type="submit" disabled={isSubmitting || signup.isPending}>
          {signup.isPending ? 'Creating account…' : 'Create account'}
        </Button>
      </form>

      <p className="text-center text-sm text-muted-foreground">
        Already have an account?{' '}
        <Link
          href={'/login' as never}
          className="font-medium text-brand-600 hover:underline"
        >
          Sign in
        </Link>
      </p>
    </div>
  );
}
