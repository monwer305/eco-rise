# 0009. Keep settings on the user; store profile pictures re-encoded, at public unguessable URLs

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Phase 2 (`docs/roadmap.md`): the apps need a profile picture and settings (units,
notifications). Belonging, not competition (`docs/product.md`): a face next to "Mira biked
today" makes the shared numbers feel like people. Private by default (ADR 0006): anonymous
people are counted, never named, so never pictured either.

Pictures are user-uploaded files: they can carry EXIF metadata (GPS coordinates of the
person's home), be malformed or hostile (parser exploits, polyglots that a browser might run as
HTML/SVG), or be decompression bombs (a few KB that decode to gigabytes). They are also personal
data, so export and deletion (ADR 0007) must cover them.

## Decision
**Settings** live in auth-service, on the user (`users.settings`, JSONB), validated by a Pydantic
model with unknown keys refused (422): `units` (metric | imperial), `time_zone` (an IANA name),
`language` (an allow-list, `en` for now) and `notifications` (`cheers`, `milestones`,
`weekly_story` default on; `product_email` default off: opt-in). Only the person's own choices
are stored; the rest are defaults, so a changed default reaches everyone who never chose.
`PATCH /users/me/settings` merges (nested too); `null` resets a key. They are preferences only:
no notification sender exists yet, and `time_zone` will later fix known issue #7.

**Pictures**
- Stored in S3-compatible object storage (SeaweedFS's S3 gateway locally and on the cluster, any
  S3 elsewhere),
  bucket `AVATAR_BUCKET`, through boto3 with an endpoint URL setting. Services never share it:
  only auth-service writes, with its own bucket-only key.
- `PUT /users/me/avatar`, multipart `file`, at most `AVATAR_MAX_BYTES` (2 MB). The type comes
  from the bytes (JPEG, PNG or WebP magic), never the filename or content type. The pixel count
  is read from the header and refused over `AVATAR_MAX_PIXELS` before anything is decoded
  (Pillow's `MAX_IMAGE_PIXELS` too, as a second guard).
- **Always re-encoded**: decoded with Pillow, turned upright (EXIF orientation), centre-cropped
  to 256x256 and written as a brand-new WebP from the pixels alone. Nothing of the original
  file survives: no EXIF/GPS, ICC profile, comments or trailing payload, and what is served is
  always a small, well-formed WebP whatever was sent. Alpha is kept.
- Key `avatars/<user_id>/<random uuid>.webp`, a new one per upload. The bucket allows anonymous
  reads of objects by key only (no listing, no writes), and `users.avatar_url` is
  `AVATAR_PUBLIC_BASE_URL` + key. Older objects under the person's prefix are deleted after a
  successful upload; `DELETE /users/me/avatar` deletes the prefix.
- **Public unguessable URLs, not signed URLs.** A picture is shown on every board page, in
  lists, cached by apps and CDNs: signed URLs would expire mid-session, change on every page
  (so never cache), and need auth-service on every view. A random 122-bit key is as hard to
  guess as a signed URL's signature; a replaced or removed picture's URL stops working at once
  (object deleted), and objects are immutable (`Cache-Control: immutable`).
- **Who sees it**: the person always (`/users/me`, export). Others only when the person is
  public: `/internal/users/profiles` returns `avatar_url` with the name for public people only,
  and leaderboard entries carry it (`null` for anonymous). Going anonymous hides the URL within
  `PROFILE_CACHE_SECONDS`, like the name. The URL itself stays loadable by anyone who already
  has it until the picture is replaced or removed (it is not access-controlled; see below).
- **Account deletion**: a fourth step of the `account_deletions` outbox (`avatar_done_at`)
  deletes everything under `avatars/<user_id>/`, retried until storage confirms; it runs
  independently of the activity and leaderboard steps, so a storage outage neither blocks
  the deletion nor loses it. No picture and no storage configured: the step is marked done.
- Errors: 413 `payload_too_large`, 415 `unsupported_media_type`, 422 `invalid_image`
  (undecodable, too many pixels), 503 `avatars_unavailable` (storage down or not configured;
  never a 500, never a storage URL or credential). The gateway passes that 503 through.
- The gateway reads the upload itself and refuses it (413) as soon as it passes
  `AVATAR_UPLOAD_MAX_BYTES` (2.25 MiB), before auth-service sees it; nginx and the ingress
  allow 3 MB on that path only (1 MB everywhere else).

## Consequences
- Pictures load without auth-service or the gateway in the path; SeaweedFS (or S3) is a new
  stateful component to run and back up (`docs/operations.md`).
- Someone who once saw a public person's picture URL can keep loading it until it changes, even
  after the person goes anonymous. Acceptable: it is the picture they chose to show, the URL
  reveals nothing else, and re-uploading or removing it ends it. If groups (Phase 4) need
  pictures visible to some people only, move to signed URLs or a proxy then.
- `AVATAR_PUBLIC_BASE_URL` is stored in each URL: changing it (a CDN in front, a new domain)
  needs a one-off update of `users.avatar_url`.
- Uploads are decoded in auth-service's worker threads (a 2 MB, 25 MP image takes well under a
  second); a flood of uploads costs CPU there. Rate limiting uploads waits until it's needed.
- SeaweedFS, not MinIO: MinIO's community images can no longer be pulled (Docker Hub repository
  gone, quay.io needs a login). SeaweedFS (Apache-2.0, `chrislusf/seaweedfs:4.59`) has an S3
  gateway with per-bucket identities: anonymous `Read` serves objects by key without allowing
  listing, which is exactly the "public but unguessable" rule above. Its anonymous access is per
  bucket, not per prefix, so the bucket holds pictures only. Any S3-compatible store works with
  the same settings if it has to be replaced again.
