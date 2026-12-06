'use client';

import { Heart, MessageCircle, MoreHorizontal, Repeat2, Share, ThumbsUp } from 'lucide-react';
import { z } from 'zod';

import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import { PlatformIcon } from '@/components/shared/PlatformIcon';
import { cn } from '@/lib/utils';
import { PLATFORMS } from '@/types/platform';

export const PostPreviewPropsSchema = z.object({
  platform: z.enum(PLATFORMS),
  content: z.string().default(''),
  media_urls: z.array(z.string()).default([]),
});

export type PostPreviewProps = z.infer<typeof PostPreviewPropsSchema>;

function InstagramPreview({ content, media }: { content: string; media: string[] }): JSX.Element {
  const cover = media[0];
  return (
    <div className="overflow-hidden rounded-md border border-gray-200 bg-white">
      <div className="flex items-center gap-2 px-3 py-2">
        <Avatar className="h-7 w-7">
          <AvatarFallback>IG</AvatarFallback>
        </Avatar>
        <span className="text-sm font-medium text-gray-900">your_handle</span>
      </div>
      <div className="relative aspect-square w-full bg-gray-100">
        {cover ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={cover} alt="Preview" className="h-full w-full object-cover" />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-xs text-gray-400">
            1:1 image
          </div>
        )}
      </div>
      <div className="space-y-1 px-3 py-2 text-sm text-gray-900">
        <div className="flex items-center gap-3 text-gray-700">
          <Heart className="h-4 w-4" aria-hidden="true" />
          <MessageCircle className="h-4 w-4" aria-hidden="true" />
          <Share className="h-4 w-4" aria-hidden="true" />
        </div>
        <p className="whitespace-pre-wrap"><span className="font-medium">your_handle</span> {content}</p>
      </div>
    </div>
  );
}

function TwitterPreview({ content }: { content: string }): JSX.Element {
  return (
    <div className="rounded-md border border-gray-200 bg-white p-3">
      <div className="flex items-start gap-3">
        <Avatar className="h-9 w-9">
          <AvatarFallback>X</AvatarFallback>
        </Avatar>
        <div className="flex-1 space-y-1">
          <div className="flex items-center gap-1 text-sm">
            <span className="font-medium text-gray-900">Your Name</span>
            <span className="text-muted-foreground">@your_handle</span>
            <MoreHorizontal className="ml-auto h-4 w-4 text-muted-foreground" aria-hidden="true" />
          </div>
          <p className="whitespace-pre-wrap text-sm text-gray-900">{content}</p>
          <div className="flex items-center gap-6 pt-2 text-muted-foreground">
            <MessageCircle className="h-4 w-4" aria-hidden="true" />
            <Repeat2 className="h-4 w-4" aria-hidden="true" />
            <Heart className="h-4 w-4" aria-hidden="true" />
            <Share className="h-4 w-4" aria-hidden="true" />
          </div>
        </div>
      </div>
    </div>
  );
}

function TikTokPreview({ content, media }: { content: string; media: string[] }): JSX.Element {
  const cover = media[0];
  return (
    <div className="overflow-hidden rounded-md border border-gray-200 bg-black">
      <div className="relative aspect-[9/16] w-full bg-gray-800">
        {cover ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={cover} alt="Preview" className="h-full w-full object-cover opacity-80" />
        ) : (
          <div className="flex h-full w-full items-center justify-center text-xs text-gray-300">
            9:16 cover
          </div>
        )}
        <div className="absolute inset-x-0 bottom-0 space-y-1 bg-gradient-to-t from-black/80 to-transparent p-3 text-white">
          <p className="text-sm font-medium">@your_handle</p>
          <p className="whitespace-pre-wrap text-xs">{content}</p>
        </div>
      </div>
    </div>
  );
}

function FacebookPreview({ content, media }: { content: string; media: string[] }): JSX.Element {
  const cover = media[0];
  return (
    <div className="overflow-hidden rounded-md border border-gray-200 bg-white">
      <div className="flex items-center gap-2 px-3 py-2">
        <Avatar className="h-9 w-9">
          <AvatarFallback>FB</AvatarFallback>
        </Avatar>
        <div className="flex flex-col">
          <span className="text-sm font-medium text-gray-900">Your Page</span>
          <span className="text-xs text-muted-foreground">Just now</span>
        </div>
      </div>
      <p className="whitespace-pre-wrap px-3 pb-2 text-sm text-gray-900">{content}</p>
      {cover ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={cover} alt="Preview" className="w-full object-cover" />
      ) : (
        <div className="aspect-video w-full bg-gray-100 text-xs text-gray-400">
          <div className="flex h-full items-center justify-center">Image</div>
        </div>
      )}
      <div className="flex items-center gap-4 px-3 py-2 text-muted-foreground">
        <ThumbsUp className="h-4 w-4" aria-hidden="true" />
        <MessageCircle className="h-4 w-4" aria-hidden="true" />
        <Share className="h-4 w-4" aria-hidden="true" />
      </div>
    </div>
  );
}

/**
 * Platform-accurate preview card. Read-only; never emits events.
 */
export function PostPreview({ platform, content, media_urls }: PostPreviewProps): JSX.Element {
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <PlatformIcon platform={platform} className={cn('h-4 w-4')} />
        <span>Preview</span>
      </div>
      {platform === 'instagram' && <InstagramPreview content={content} media={media_urls} />}
      {platform === 'twitter' && <TwitterPreview content={content} />}
      {platform === 'tiktok' && <TikTokPreview content={content} media={media_urls} />}
      {platform === 'facebook' && <FacebookPreview content={content} media={media_urls} />}
    </div>
  );
}
