'use client';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { PlatformIcon } from '@/components/shared/PlatformIcon';
import {
  useConnectChannel,
  useDisconnectChannel,
  type Channel,
} from '@/hooks/use-channels';
import { cn } from '@/lib/utils';
import { PLATFORM_LABELS } from '@/types/platform';

interface ChannelCardProps {
  channel: Channel;
  className?: string;
}

/**
 * Connected channel card: avatar, display_name, platform indicator, status
 * badge, and reconnect/disconnect actions
 * (CLAUDE.md §6 channels/ChannelCard, §17.7).
 */
export function ChannelCard({
  channel,
  className,
}: ChannelCardProps): JSX.Element {
  const connect = useConnectChannel();
  const disconnect = useDisconnectChannel();

  const initials = (channel.display_name || PLATFORM_LABELS[channel.platform])
    .slice(0, 2)
    .toUpperCase();

  const needsReconnect = channel.status === 'NEEDS_RECONNECT';

  const handleReconnect = (): void => {
    connect.mutate(channel.platform, {
      onSuccess: (data) => {
        window.location.href = data.authorize_url;
      },
    });
  };

  const handleDisconnect = (): void => {
    disconnect.mutate(channel.id);
  };

  return (
    <article
      className={cn(
        'flex items-center gap-4 rounded-lg border border-border bg-background p-4',
        className,
      )}
    >
      <Avatar className="h-10 w-10">
        {channel.avatar_url ? (
          <AvatarImage
            src={channel.avatar_url ?? undefined}
            alt={channel.display_name ?? PLATFORM_LABELS[channel.platform]}
          />
        ) : null}
        <AvatarFallback>{initials}</AvatarFallback>
      </Avatar>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <p className="truncate text-sm font-medium text-foreground">
            {channel.display_name ?? PLATFORM_LABELS[channel.platform]}
          </p>
          <PlatformIcon platform={channel.platform} className="h-3.5 w-3.5" />
        </div>
        <p className="truncate text-xs text-muted-foreground">
          {PLATFORM_LABELS[channel.platform]}
        </p>
      </div>

      {channel.status === 'ACTIVE' ? (
        <Badge variant="success">Active</Badge>
      ) : needsReconnect ? (
        <Badge variant="warning">Needs reconnect</Badge>
      ) : (
        <Badge variant="outline">Disconnected</Badge>
      )}

      <div className="flex items-center gap-2">
        {needsReconnect || channel.status === 'DISCONNECTED' ? (
          <Button
            variant="outline"
            size="sm"
            onClick={handleReconnect}
            disabled={connect.isPending}
          >
            Reconnect
          </Button>
        ) : null}
        <Button
          variant="ghost"
          size="sm"
          onClick={handleDisconnect}
          disabled={disconnect.isPending}
        >
          Disconnect
        </Button>
      </div>
    </article>
  );
}
