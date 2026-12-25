import { api } from '@/lib/api';

/** `POST /media/upload-url` response (backend UploadUrlResponse). */
interface UploadUrlResponse {
  asset_id: string;
  upload_url: string;
  key: string;
  cdn_url: string;
}

export interface MediaAsset {
  id: string;
  cdn_url: string;
  mime_type: string;
}

/**
 * Upload a file to R2 via a presigned URL, then confirm it with the API.
 * Body and response follow the backend media presenters: `content_type` and
 * `size_bytes` in, `asset_id` out.
 */
export async function uploadFile(file: File): Promise<MediaAsset> {
  const presigned = await api
    .post('media/upload-url', {
      json: { filename: file.name, content_type: file.type, size_bytes: file.size },
    })
    .json<UploadUrlResponse>();
  const put = await fetch(presigned.upload_url, {
    method: 'PUT',
    headers: { 'Content-Type': file.type },
    body: file,
  });
  if (!put.ok) throw new Error(`Upload failed (${put.status})`);
  // Confirm takes an optional-fields JSON body; an empty object is valid.
  await api.post(`media/${presigned.asset_id}/confirm`, { json: {} }).json();
  return { id: presigned.asset_id, cdn_url: presigned.cdn_url, mime_type: file.type };
}
