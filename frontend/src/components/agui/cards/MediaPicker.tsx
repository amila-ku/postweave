'use client';

import { UploadCloud } from 'lucide-react';
import { useCallback, useState } from 'react';
import { useDropzone } from 'react-dropzone';
import { z } from 'zod';

import { api } from '@/lib/api';
import { cn } from '@/lib/utils';
import type { AgUiCardEventHandler } from '../events/agui-event-types';

const MediaAssetSchema = z.object({
  id: z.string(),
  cdn_url: z.string(),
  mime_type: z.string(),
});

export const MediaPickerPropsSchema = z.object({
  assets: z.array(MediaAssetSchema).default([]),
  selected_ids: z.array(z.string()).default([]),
});

export type MediaPickerProps = z.infer<typeof MediaPickerPropsSchema> & {
  onEvent?: AgUiCardEventHandler;
};

interface UploadResponse {
  id: string;
  upload_url: string;
  cdn_url: string;
}

interface MediaAsset {
  id: string;
  cdn_url: string;
  mime_type: string;
}

async function uploadFile(file: File): Promise<MediaAsset> {
  const presigned = await api
    .post('media/upload-url', {
      json: { filename: file.name, mime_type: file.type, size: file.size },
    })
    .json<UploadResponse>();
  await fetch(presigned.upload_url, {
    method: 'PUT',
    headers: { 'Content-Type': file.type },
    body: file,
  });
  await api.post(`media/${presigned.id}/confirm`).json();
  return { id: presigned.id, cdn_url: presigned.cdn_url, mime_type: file.type };
}

/**
 * R2 media browser + react-dropzone uploader.
 *
 * Validates per-file via dropzone accept; per-platform validation lives in
 * the backend. Emits `media_selected` on grid toggle and `media_uploaded`
 * after each successful R2 upload.
 */
export function MediaPicker({
  assets,
  selected_ids,
  onEvent,
}: MediaPickerProps): JSX.Element {
  const [localAssets, setLocalAssets] = useState<MediaAsset[]>(assets);
  const [selected, setSelected] = useState<string[]>(selected_ids);
  const [uploading, setUploading] = useState(false);

  const toggle = useCallback(
    (id: string) => {
      const next = selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id];
      setSelected(next);
      onEvent?.('media_selected', { ids: next });
    },
    [onEvent, selected],
  );

  const onDrop = useCallback(
    async (files: File[]) => {
      if (!files.length) return;
      setUploading(true);
      try {
        for (const file of files) {
          try {
            const asset = await uploadFile(file);
            setLocalAssets((prev) => [asset, ...prev]);
            setSelected((prev) => [...prev, asset.id]);
            onEvent?.('media_uploaded', asset);
          } catch (err) {
            console.warn('[media] upload failed', err);
          }
        }
      } finally {
        setUploading(false);
      }
    },
    [onEvent],
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { 'image/*': [], 'video/*': [] },
  });

  return (
    <div className="space-y-3">
      <div
        {...getRootProps()}
        role="button"
        aria-label="Upload media"
        className={cn(
          'flex cursor-pointer flex-col items-center justify-center gap-1 rounded-md border border-dashed p-4 text-center text-xs transition-colors',
          'focus:outline-none focus:ring-2 focus:ring-brand-400 focus:ring-offset-1',
          isDragActive
            ? 'border-brand-400 bg-brand-50/40 text-brand-800'
            : 'border-gray-200 bg-white text-muted-foreground hover:border-brand-200',
        )}
      >
        <input {...getInputProps()} aria-label="Choose files to upload" />
        <UploadCloud className="h-5 w-5" aria-hidden="true" />
        <p>{uploading ? 'Uploading…' : isDragActive ? 'Drop to upload' : 'Drop media here or click to browse'}</p>
      </div>

      {localAssets.length > 0 ? (
        <div className="grid grid-cols-3 gap-2" role="list" aria-label="Available media">
          {localAssets.map((asset) => {
            const isImage = asset.mime_type.startsWith('image/');
            const active = selected.includes(asset.id);
            return (
              <button
                key={asset.id}
                type="button"
                aria-pressed={active}
                onClick={() => toggle(asset.id)}
                className={cn(
                  'relative aspect-square overflow-hidden rounded-md border transition-colors',
                  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-1',
                  active ? 'border-brand-400 ring-2 ring-brand-400/30' : 'border-gray-200',
                )}
              >
                {isImage ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={asset.cdn_url} alt="" className="h-full w-full object-cover" />
                ) : (
                  <div className="flex h-full w-full items-center justify-center bg-gray-100 text-xs text-muted-foreground">
                    Video
                  </div>
                )}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
