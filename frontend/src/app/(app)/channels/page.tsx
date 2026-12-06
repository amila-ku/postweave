'use client';

import { Plug } from 'lucide-react';

import { PageHeader } from '@/components/layout/PageHeader';
import { ChannelCard } from '@/components/channels/ChannelCard';
import { ChannelConnectButton } from '@/components/channels/ChannelConnectButton';
import { EmptyState } from '@/components/shared/EmptyState';
import { Skeleton } from '@/components/ui/skeleton';
import { useChannels } from '@/hooks/use-channels';
import { PLATFORMS } from '@/types/platform';

/**
 * Connected accounts page. Top section: connected channels grid. Bottom
 * section: connect-new section listing all 4 supported platforms
 * (CLAUDE.md §18.2).
 */
export default function ChannelsPage(): JSX.Element {
  const { data, isLoading } = useChannels();
  const channels = data ?? [];
  const connectedPlatforms = new Set(channels.map((c) => c.platform));
  const availablePlatforms = PLATFORMS.filter((p) => !connectedPlatforms.has(p));

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Channels"
        description="Connect Instagram, Facebook, TikTok, and X / Twitter accounts."
      />

      <section className="flex flex-col gap-3">
        <h2 className="text-sm font-medium text-muted-foreground">Connected</h2>
        {isLoading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 2 }).map((_, i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        ) : channels.length === 0 ? (
          <EmptyState
            icon={<Plug className="h-8 w-8" aria-hidden="true" />}
            title="No channels connected"
            description="Connect a social account below to start scheduling posts."
            cta={<ChannelConnectButton platform="instagram" />}
          />
        ) : (
          <div className="flex flex-col gap-2">
            {channels.map((c) => (
              <ChannelCard key={c.id} channel={c} />
            ))}
          </div>
        )}
      </section>

      {availablePlatforms.length > 0 ? (
        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-medium text-muted-foreground">Connect a new account</h2>
          <div className="flex flex-wrap gap-3">
            {availablePlatforms.map((p) => (
              <ChannelConnectButton key={p} platform={p} variant="outline" />
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
