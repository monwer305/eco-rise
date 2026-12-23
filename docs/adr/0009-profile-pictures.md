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
  (Pillow's `MAX_IMAGE_PIXELS` too, as a second guard). The cap is 16,777,216 (4096x4096):
  every phone's default photo (12 MP, 4032x3024) fits. PNG and WebP, decoded at full size, stop
  at `AVATAR_MAX_PIXELS_FULL_DECODE`, 9,437,184 (3072x3072); screenshots and exported pictures
  fit. Those caps are what bound memory (below).
- **Memory**: a decoded picture costs width x height x 4 bytes (RGBA), 36 MiB for a PNG at its
  cap, so nothing else may be that large. JPEGs are decoded already scaled down (`draft`: 1/2, 1/4 or
  1/8 scale, never below 512 px). Any other image is cropped to its centre square, converted
  and shrunk by an integer factor strip by strip right after decoding (a whole-image `convert`
  or `reduce` of RGBA makes a full-size premultiplied copy: 128 MiB), and the original is
  closed at once. 16-bit PNGs work (16-bit colour decodes to 8 bits; 16-bit grey is scaled to
  8 bits after shrinking). Measured peaks of one picture (high-water mark of a fresh process,
  tested in `tests/test_avatars.py`): PNG RGBA at its cap +39 MiB, 16-bit RGBA +38 MiB, JPEG
  at its cap +3 MiB; before this design a 4096x4096 PNG took +260 MiB.
- **Malloc arenas**: freeing isn't enough. glibc gives each thread that allocates its own
  arena and keeps freed memory there; decoding on anyio's worker threads (up to 40) left up to
  60-130 MiB in each, so auth-service grew to ~2.4 GiB under parallel uploads and stayed there.
  So decoding runs only on a dedicated `ThreadPoolExecutor` of `AVATAR_MAX_CONCURRENT` threads
  (created lazily, shut down in the lifespan), each picture ends with `malloc_trim(0)` (glibc;
  skipped where it doesn't exist), and auth-service runs with `MALLOC_ARENA_MAX=2` (compose and
  Kubernetes). Measured in the auth-service image (cgroup `memory.peak` / `memory.current`, the
  app imported, 40 parallel uploads of a 16-bit RGBA PNG at its cap): +94 MiB at the peak,
  back to the baseline right after (before: +2.4 GiB, kept).
- **Concurrency and rate**: at most `AVATAR_MAX_CONCURRENT` (2) pictures are decoded at once
  per process (the pool's threads, a slot each); a request that can't get a slot within
  `AVATAR_BUSY_TIMEOUT_SECONDS` (5) gets 503 `avatars_busy` with `Retry-After: 5`. A 503
  rather than a 429: it isn't the caller's fault, and clients retry it like
  `avatars_unavailable`. Each person may upload `AVATAR_UPLOAD_RATE_LIMIT` (10) pictures per
  `AVATAR_UPLOAD_RATE_WINDOW_SECONDS` (an hour): 429 with `Retry-After`, checked before the
  body is read (Redis-backed like every auth limit; without Redis it does nothing, known
  issue #8).
- **Always re-encoded**: decoded with Pillow, turned upright (EXIF orientation), centre-cropped
  to 256x256 and written as a brand-new WebP from the pixels alone. Nothing of the original
  file survives: no EXIF/GPS, ICC profile, comments or trailing payload, and what is served is
  always a small, well-formed WebP whatever was sent. Alpha is kept.
- Key `avatars/<user_id>/<random uuid>.webp`, a new one per upload. The bucket allows anonymous
  reads of objects by key only (no listing, no writes), and `users.avatar_url` is
  `AVATAR_PUBLIC_BASE_URL` + key. Older objects under the person's prefix are deleted after a
  successful upload; `DELETE /users/me/avatar` deletes the prefix.
- **One change at a time per person**: after decoding (unlocked), an upload locks the person's
  row (`SELECT ... FOR UPDATE`), stores the new object, sweeps leftovers keeping the new and the
  current object, commits the new URL, and only then deletes the previous object. Removing a
  picture locks the row too. So concurrent uploads can't delete each other's objects (the
  committed URL always exists), and an upload can't land after the account's deletion swept the
  prefix: the deletion waits for the lock, or the upload finds the row gone and stores nothing
  (the generic 401).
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
  (undecodable, too many pixels) or `validation_error` (malformed multipart body), 429
  `rate_limited`, 503 `avatars_busy` or `avatars_unavailable` (storage down or not configured;
  never a 500, never a storage URL or credential). The gateway passes exactly those two 503
  codes through; any other 5xx from auth-service is still its generic 502.
- **Storage is reachable through one port only.** SeaweedFS's master, volume and filer listen
  on 127.0.0.1; its S3 gateway (8334; its gRPC port, which can rewrite identities without
  authentication, follows the S3 bind address) on 127.0.0.1 in the Kubernetes pod, and on an
  internal compose network shared with the proxy alone (a shared network namespace there broke
  on every SeaweedFS restart); Iceberg, Lance and the embedded IAM API are off. An nginx in
  front of it (a second container in the pod; its own container in compose) serves 8333: signed
  requests pass through unchanged, anonymous ones only as GET/HEAD of
  `/<bucket>/avatars/<id>/<uuid>.webp` without a query string (no `?uploads`, `?location`,
  `?acl`, `?tagging`, no bucket HEAD): 403 otherwise. Compose publishes 8333 on 127.0.0.1 only;
  on Kubernetes a NetworkPolicy admits only auth-service pods and the ingress controller.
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
- Uploads are decoded in auth-service's worker threads (a picture at the cap takes a few hundred
  ms and at most ~70 MiB, two at a time). A flood from many accounts can keep both slots busy
  (503 `avatars_busy` for everyone else for a while); known issue #19.
- SeaweedFS, not MinIO: MinIO's community images can no longer be pulled (Docker Hub repository
  gone, quay.io needs a login). SeaweedFS (Apache-2.0, `chrislusf/seaweedfs:4.59`) has an S3
  gateway with per-bucket identities: anonymous `Read` serves objects by key without allowing
  listing, which is exactly the "public but unguessable" rule above. Its anonymous access is per
  bucket, not per prefix (and allows `?uploads`, `?location`, bucket HEAD): the nginx in front
  narrows it, and the bucket holds pictures only. Any S3-compatible store works with
  the same settings if it has to be replaced again.
