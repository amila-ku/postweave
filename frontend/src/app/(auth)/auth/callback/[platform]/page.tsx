'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { completeOAuthCallback } from '@/hooks/use-channels';
import { ApiError } from '@/lib/api';
import { PLATFORMS, type Platform, PLATFORM_LABELS } from '@/types/platform';

type CallbackStatus = 'pending' | 'success' | 'error';

interface CallbackPageProps {
  params: { platform: string };
}

function isPlatform(value: string): value is Platform {
  return (PLATFORMS as readonly string[]).includes(value);
}

/**
 * OAuth redirect handler — all 4 platforms (CLAUDE.md §18).
 *
 * Reads `code` and `state` from the URL, POSTs them to the backend's
 * `/channels/{platform}/callback` endpoint, then surfaces success or
 * failure before routing back to /channels.
 */
export default function OAuthCallbackPage({
  params,
}: CallbackPageProps): JSX.Element {
  const router = useRouter();
  const search = useSearchParams();
  const rawPlatform = params.platform;
  const isKnownPlatform = isPlatform(rawPlatform);
  const platformLabel = isKnownPlatform
    ? PLATFORM_LABELS[rawPlatform]
    : rawPlatform;

  const [status, setStatus] = useState<CallbackStatus>('pending');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const exchanged = useRef(false);

  useEffect(() => {
    if (!isKnownPlatform) {
      setStatus('error');
      setErrorMessage(`Unknown platform "${rawPlatform}".`);
      return;
    }

    const code = search.get('code');
    const state = search.get('state');
    const platformError = search.get('error');

    if (platformError) {
      setStatus('error');
      setErrorMessage(platformError);
      return;
    }
    if (!code || !state) {
      setStatus('error');
      setErrorMessage('Missing authorization parameters.');
      return;
    }

    if (exchanged.current) return;
    exchanged.current = true;
    let cancelled = false;
    (async () => {
      try {
        await completeOAuthCallback(rawPlatform, code, state);
        if (!cancelled) {
          setStatus('success');
          window.setTimeout(() => router.push('/channels'), 1200);
        }
      } catch (err) {
        if (cancelled) return;
        const message =
          err instanceof ApiError
            ? err.problem.detail || err.problem.title
            : err instanceof Error
              ? err.message
              : 'Unexpected error completing connection.';
        setStatus('error');
        setErrorMessage(message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isKnownPlatform, rawPlatform, router, search]);

  return (
    <div className="flex flex-col items-center gap-4 text-center">
      {status === 'pending' ? (
        <>
          <Loader2
            className="h-6 w-6 animate-spin text-brand-400"
            aria-hidden="true"
          />
          <h1 className="text-lg font-medium text-foreground">
            Connecting {platformLabel}…
          </h1>
          <p className="text-sm text-muted-foreground">
            Hang tight — finishing the authorization handshake.
          </p>
        </>
      ) : null}

      {status === 'success' ? (
        <>
          <CheckCircle2 className="h-6 w-6 text-green-600" aria-hidden="true" />
          <h1 className="text-lg font-medium text-foreground">
            {platformLabel} connected
          </h1>
          <p className="text-sm text-muted-foreground">
            Redirecting you back to channels…
          </p>
        </>
      ) : null}

      {status === 'error' ? (
        <>
          <AlertTriangle className="h-6 w-6 text-red-600" aria-hidden="true" />
          <h1 className="text-lg font-medium text-foreground">
            Couldn&apos;t connect {platformLabel}
          </h1>
          <p className="text-sm text-muted-foreground">
            {errorMessage ?? 'Please try again from the channels page.'}
          </p>
          <Button variant="outline" onClick={() => router.push('/channels')}>
            Back to channels
          </Button>
        </>
      ) : null}
    </div>
  );
}
