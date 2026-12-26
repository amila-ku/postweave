'use client';

import { useParams, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useConnectChannel } from '@/hooks/use-channels';
import { useIsMounted } from '@/hooks/use-is-mounted';
import { ApiError } from '@/lib/api';
import { PLATFORMS, PLATFORM_LABELS, type Platform } from '@/types/platform';

/**
 * Per-platform OAuth initiation page. Shows a "Connecting to X…" state,
 * triggers `POST /channels/{platform}/connect`, then redirects to the
 * returned authorize_url (CLAUDE.md §18).
 */
function isPlatform(value: string): value is Platform {
  return (PLATFORMS as readonly string[]).includes(value);
}

export default function ConnectChannelPage(): JSX.Element {
  // Route params are a Promise in Next 16 page props; read them with the hook.
  const params = useParams<{ platform: string }>();
  const router = useRouter();
  const rawPlatform = params.platform;
  const known = isPlatform(rawPlatform);
  const label = known ? PLATFORM_LABELS[rawPlatform] : rawPlatform;

  const connect = useConnectChannel();
  const [error, setError] = useState<string | null>(null);
  const fired = useRef(false);
  const mounted = useIsMounted();

  useEffect(() => {
    if (!known) {
      setError(`Unknown platform "${rawPlatform}".`);
      return;
    }
    if (fired.current) return;
    fired.current = true;
    // Await mutateAsync rather than passing callbacks to mutate(): those are
    // dropped once the observer unsubscribes, which React's dev double mount
    // does right after this run, so the redirect would never happen.
    (async () => {
      try {
        const data = await connect.mutateAsync(rawPlatform);
        if (!mounted.current) return;
        window.location.href = data.authorize_url;
      } catch (err) {
        if (!mounted.current) return;
        setError(
          err instanceof ApiError
            ? err.problem.detail || err.problem.title
            : err instanceof Error
              ? err.message
              : 'Could not start the connection.',
        );
      }
    })();
    // We deliberately fire the mutation exactly once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [known, rawPlatform]);

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 text-center">
      {error ? (
        <>
          <AlertTriangle className="h-6 w-6 text-red-600" aria-hidden="true" />
          <h1 className="text-lg font-medium text-foreground">
            Couldn&apos;t start the {label} flow
          </h1>
          <p className="max-w-md text-sm text-muted-foreground">{error}</p>
          <Button variant="outline" onClick={() => router.push('/channels')}>
            Back to channels
          </Button>
        </>
      ) : (
        <>
          <Loader2 className="h-6 w-6 animate-spin text-brand-400" aria-hidden="true" />
          <h1 className="text-lg font-medium text-foreground">
            Connecting to {label}…
          </h1>
          <p className="text-sm text-muted-foreground">
            We&apos;re redirecting you to {label} to authorize Postweave.
          </p>
        </>
      )}
    </div>
  );
}
