# ADR-004: Media Storage Backend

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Critical — entirely absent from original plan

---

## Context

The data model references `MediaAsset` entities and the frontend includes `react-dropzone`, but the original plan had no specification for where uploaded images and videos are stored. Social platforms require either direct media URLs or platform-specific chunked upload flows. Storing binary files in PostgreSQL is not viable for production.

Options evaluated:

| Option | Egress cost | CDN included | Complexity |
|---|---|---|---|
| AWS S3 | High (~$0.09/GB) | Via CloudFront (extra cost) | Medium |
| Cloudflare R2 | **Zero egress** | Via Cloudflare CDN (included) | Low |
| Google Cloud Storage | Medium | Via Cloud CDN (extra cost) | Medium |
| Self-hosted MinIO | Zero (infra cost) | No | High |

## Decision

**Cloudflare R2** as the primary object storage backend.

Rationale: zero egress fees are significant for a media-heavy platform where users upload images and videos that are served back in preview and to social platforms. R2 is S3-compatible, meaning the `boto3`/`aioboto3` SDK works without modification and migration to S3 is straightforward if needed.

### Upload flow

Direct-to-R2 via presigned URLs to avoid routing large files through the API server:

```
1. Client requests presigned upload URL from API
   POST /api/v1/media/upload-url
   → { upload_url, media_asset_id, expires_at }

2. Client uploads file directly to R2 using the presigned URL
   PUT {upload_url} (binary file body)

3. Client notifies API that upload is complete
   POST /api/v1/media/{media_asset_id}/confirm
   → API validates file exists in R2, records metadata, returns CDN URL

4. CDN URL stored in MediaAsset entity, used for social platform publishing
```

### Security

- Presigned URLs expire after 10 minutes.
- File type validation: magic bytes check server-side on confirm (not just MIME type header — those are spoofable).
- Max file sizes enforced: images 20MB, videos 500MB.
- Private assets (drafts not yet published): served via signed CDN URLs with 1-hour expiry.
- Public assets (published posts): served via public CDN URL.

### MediaAsset entity additions

```
MediaAsset:
  id: UUID
  workspace_id: UUID
  r2_key: str              # object key in R2 bucket
  cdn_url: str             # public or signed CDN URL base
  mime_type: str
  file_size_bytes: int
  width_px: int | None
  height_px: int | None
  duration_seconds: float | None   # for video
  status: PENDING | READY | FAILED
  created_at: datetime
```

### Module structure

`modules/media/` follows standard CA layers. The R2 client lives in `frameworks/`, the upload URL generation and confirm logic in `use_cases/`, the R2 gateway interface defined as a port in `use_cases/ports.py`.

## Consequences

**Positive**
- Zero egress cost — significant saving as platform scales.
- Presigned upload bypasses API server for large files.
- S3-compatible SDK means no vendor lock-in at the code level.

**Negative / trade-offs**
- Cloudflare R2 has less ecosystem tooling than S3 (fewer integrations, smaller community docs).
- Requires Cloudflare account and R2 bucket setup before Phase 1 media work begins.

## Environment variables added

```
R2_ACCOUNT_ID=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_BUCKET_NAME=socialscheduler-media
R2_PUBLIC_CDN_URL=https://media.yourdomain.com   # Cloudflare R2 custom domain
```
