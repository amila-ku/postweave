'use client';

import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { useConnectChannel } from '@/hooks/use-channels';
import { ApiError } from '@/lib/api';
import { PLATFORM_LABELS, type Platform } from '@/types/platform';

interface ChannelConnectButtonProps {
  platform: Platform;
  variant?: 'default' | 'outline';
  onError?: (message: string) => void;
}

/**
 * Initiates an OAuth flow for the given platform. POSTs to
 * `/channels/{platform}/connect`, then redirects the browser to the returned
 * `authorize_url` (CLAUDE.md §6 channels/ChannelConnectButton).
 */
export function ChannelConnectButton({
  platform,
  variant = 'default',
  onError,
}: ChannelConnectButtonProps): JSX.Element {
  const connect = useConnectChannel();

  const handleClick = (): void => {
    connect.mutate(platform, {
      onSuccess: (data) => {
        window.location.href = data.authorize_url;
      },
      onError: (err) => {
        const message =
          err instanceof ApiError
            ? err.problem.detail || err.problem.title
            : err.message;
        onError?.(message);
      },
    });
  };

  return (
    <Button variant={variant} onClick={handleClick} disabled={connect.isPending}>
      {connect.isPending ? (
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      ) : (
        <PlatformIcon platform={platform} />
      )}
      Connect {PLATFORM_LABELS[platform]}
    </Button>
  );
}
