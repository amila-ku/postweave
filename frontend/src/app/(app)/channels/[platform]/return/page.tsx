'use client';

import { useParams, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useSyncChannel } from '@/hooks/use-channels';
import { ApiError } from '@/lib/api';
import { PLATFORMS, PLATFORM_LABELS, type Platform } from '@/types/platform';

/** Post for Me platform names → our platform literals. */
const POSTFORME_TO_PLATFORM: Record<string, Platform> = {
  x: 'twitter',
  instagram: 'instagram',
  facebook: 'facebook',
  tiktok: 'tiktok',
};

function isPlatform(value: string): value is Platform {
  return (PLATFORMS as readonly string[]).includes(value);
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.problem.detail || err.problem.title;
  if (err instanceof Error) return err.message;
  return 'Something went wrong while finishing the connection.';
}

/** Turn Post for Me's `error` query value into something a user can act on. */
function providerErrorMessage(raw: string | null, label: string): string {
  if (raw && raw.includes('External Id already exists')) {
    return `This ${label} account is already connected to another Postweave workspace. Disconnect it there first, then try again.`;
  }
  if (raw) return raw.split('|').join(' · ');
  return `The ${label} authorization was cancelled or failed. Try connecting again.`;
}

/**
 * Landing page after the Post for Me–hosted authorize flow (ADR-016).
 *
 * Quickstart projects have ONE redirect URL, set in the Post for Me
 * dashboard: `<frontend>/channels/postforme/return`. Post for Me appends
 * `provider`, `isSuccess`, `accountIds` and optionally `error`. Projects
 * with their own app credentials may instead redirect per platform to
 * `/channels/{platform}/return` with the same query parameters.
 *
 * We never trust `accountIds` from the URL: the backend sync lists only
 * accounts Post for Me has tagged with the caller's workspace.
 */
export default function ConnectReturnPage(): JSX.Element {
  // Route params are a Promise in Next 16 page props; read them with the hook.
  const params = useParams<{ platform: string }>();
  const router = useRouter();
  const sync = useSyncChannel();
  const [error, setError] = useState<string | null>(null);
  const [label, setLabel] = useState<string>('account');
  const fired = useRef(false);
  // Tracks whether the page is still on screen. A per-run "cancelled" flag
  // breaks under React's dev double mount: the first run is cancelled, the
  // second is skipped by the guard above, and the result is dropped.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    if (fired.current) return;
    fired.current = true;

    const search = new URLSearchParams(window.location.search);
    // Keep provider ids out of browser history.
    window.history.replaceState({}, '', window.location.pathname);

    const fromPath = params.platform;
    const providerName = search.get('provider') ?? '';
    const platform: Platform | undefined =
      fromPath === 'postforme'
        ? POSTFORME_TO_PLATFORM[providerName]
        : isPlatform(fromPath)
          ? fromPath
          : undefined;

    if (!platform) {
      setError(
        `Unknown platform "${fromPath === 'postforme' ? providerName : fromPath}".`,
      );
      return;
    }
    const platformLabel = PLATFORM_LABELS[platform];
    setLabel(platformLabel);

    if (search.get('isSuccess') === 'false') {
      setError(providerErrorMessage(search.get('error'), platformLabel));
      return;
    }

    (async () => {
      try {
        const result = await sync.mutateAsync(platform);
        if (!mounted.current) return;
        if (result.synced > 0) {
          router.push('/channels');
        } else {
          setError(
            `No ${platformLabel} account came back from the connection. It may not have finished authorizing — try connecting again.`,
          );
        }
      } catch (err) {
        if (mounted.current) setError(errorMessage(err));
      }
    })();
    // Run exactly once on mount: the query string is consumed above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-4 text-center">
      {error ? (
        <>
          <AlertTriangle className="h-6 w-6 text-red-600" aria-hidden="true" />
          <h1 className="text-lg font-medium text-foreground">
            Couldn&apos;t finish the {label} connection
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
            Finishing your {label} connection…
          </h1>
          <p className="text-sm text-muted-foreground">
            We&apos;re syncing your {label} account into Postweave.
          </p>
        </>
      )}
    </div>
  );
}
