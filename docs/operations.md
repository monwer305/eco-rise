# Operations: metrics, alerts, error tracking

EcoRise's promise is that every activity counts. This page is how we notice when one doesn't:
a score event stuck or dropped between activity-service and the leaderboard means someone's
contribution is missing from the totals everyone sees.

## What's in place

| Piece | Where | Off by default? |
| --- | --- | --- |
| Prometheus metrics in every service | `eco_common/observability.py`, served on `METRICS_PORT` | yes: unset = no metrics server (tests, `make run`) |
| Alert rules, with unit tests | `monitoring/prometheus/alerts.yml`, `alerts.test.yml` | |
| Prometheus, Alertmanager, Grafana for the Docker stack | `monitoring/`, `docker-compose.yml` profile `monitoring` | yes: `make monitoring-up` |
| Error tracking (Sentry) | `eco_common/observability.py` | yes: only with `SENTRY_DSN` |

Metrics are served on their own port (9000 in the stack and in Kubernetes), never on the API
port, so the ingress and the gateway can't expose them.

## Running it locally

```bash
make stack-up        # the services, with METRICS_PORT=9000
make monitoring-up   # Prometheus :9090, Alertmanager :9093, Grafana :3001 on 127.0.0.1 (no login, read-only)
make monitoring-check   # validate configs + unit-test the alert rules (also runs in CI)
```

Grafana opens on the **EcoRise overview** dashboard. Alerts are emailed to MailHog
(http://localhost:8025), so the whole path can be tried: for example, publish a malformed event
(`rabbitmqadmin publish exchange=eco.events routing_key=activity.logged payload=x` inside
the RabbitMQ container) and `ScoreEventsDeadLettered` arrives by email about two minutes later.

In Kubernetes the pods carry `prometheus.io/scrape|port|path` annotations, so a cluster's
Prometheus (for example kube-prometheus-stack) finds them; load `alerts.yml` into it. There's
no Prometheus in the minikube setup itself.

## Metrics

| Metric | Labels | Meaning |
| --- | --- | --- |
| `ecorise_http_requests_total` | service, method, route, status | Requests by route *template* (`/v1/activities/{activity_id}`) |
| `ecorise_http_request_duration_seconds` | service, method, route | Latency histogram |
| `ecorise_award_outbox_pending` | | Awards waiting to reach the leaderboard (activity-service) |
| `ecorise_award_outbox_oldest_age_seconds` | | Age of the oldest waiting award; 0 when empty |
| `ecorise_award_deliveries_total` | result (`delivered`, `failed`) | Outbox delivery attempts |
| `ecorise_account_deletions_pending` | | Deleted accounts whose data is not deleted everywhere yet: activity, leaderboard or profile pictures (auth-service) |
| `ecorise_account_deletions_oldest_age_seconds` | | Age of the oldest waiting deletion; 0 when empty |
| `ecorise_account_deletions_requested_total` | | Accounts deleted by their owner |
| `ecorise_account_deletion_attempts_total` | service (a deletion step: `activity`, `leaderboard`, `avatar`), result (`done`, `failed`) | Calls asking a service (or object storage) to delete a person's data |
| `ecorise_account_deletion_steps_pending` | step (the registered steps, ADR 0012) | Waiting deletions with this step not done yet (auth-service) |
| `ecorise_leaderboard_consumer_enabled` | | 1 when `RABBITMQ_URL` is set |
| `ecorise_leaderboard_consumer_up` | | 1 while consuming from RabbitMQ |
| `ecorise_leaderboard_dead_letter_messages` | | Messages in `leaderboard_queue.dead` (read every 30 s) |
| `ecorise_leaderboard_events_total` | outcome (`applied`, `duplicate`, `retried`, `dead_lettered`, `invalid`) | Score events received |
| `ecorise_circle_reports_open` | | Reports about circles nobody has handled (community-service, whatever `CIRCLES_ENABLED` says): counted in the database at each scrape, so the same on every replica (use `max`); `NaN` when it can't be read |

New metrics: name them `ecorise_<what>_<unit>`, never put ids, emails or other per-user values
in labels (each value is a new time series), and add a panel or an alert only if someone would
act on it.

## Alerts and what to do

### ScoreEventsDeadLettered (page)
A score event couldn't be applied, was retried once, and is parked in `leaderboard_queue.dead`.
That person's points are missing until someone acts.
1. Open the message in the RabbitMQ UI (stack: http://localhost:15672) and the leaderboard
   logs around that time: `Failed to apply leaderboard event` or `Dead-lettering invalid leaderboard message`.
2. Fix the cause (database down, a bug, a malformed producer).
3. Move the messages back to `leaderboard_queue` (UI: *Move messages*, with the shovel plugin;
   or re-publish). Replays are safe: `event_id` makes duplicates no-ops.
4. A malformed message that can never be applied: record what it was, then purge it.

### AwardsStuckInOutbox (page)
An award has waited more than 10 minutes in activity-service's outbox. Nothing is lost (it's
retried, with backoff up to `OUTBOX_RETRY_MAX_SECONDS`), but people don't see their points.
Look for `Award not delivered, will retry` in the activity-service logs: usually RabbitMQ or
community-service is down, or `INTERNAL_SECRET` differs between the two services.

### AccountDeletionsStuck (warning)
Someone deleted their account more than an hour ago (10 minutes in a row), but activity-service
or community-service still has their data (their logs, points or cheers), or object storage
still has their profile pictures. The account itself
is gone; this is a privacy promise (and GDPR) we're late on, not an outage. auth-service keeps
retrying (backoff up to `ACCOUNT_DELETION_RETRY_MAX_SECONDS`).
1. `ecorise_account_deletion_steps_pending` names the step that waits. Look for `Account
   deletion step failed` (with `step`) and `Account data not deleted everywhere yet, will retry`
   in the auth-service logs, or at the table: `SELECT d.user_id, d.requested_at, s.step,
   s.attempts, s.last_error, s.last_attempt_at FROM account_deletions d JOIN
   account_deletion_steps s USING (user_id) WHERE s.done_at IS NULL ORDER BY d.requested_at;`
   (auth database; ADR 0012). A step that waits for another (leaderboard after activity) has 0
   attempts.
2. `... answered 401` or `403`: `INTERNAL_SECRET` differs between auth-service and that service.
   `ConnectError` / `not configured`: the service is down, or auth-service's
   `ACTIVITY_SERVICE_URL` / `LEADERBOARD_SERVICE_URL` is wrong or unset.
   `StorageUnavailable: avatar storage failed` / `avatar storage is not configured`: SeaweedFS/S3 is
   down, auth-service's key was refused, or `AVATAR_BUCKET` / `AVATAR_PUBLIC_BASE_URL` was unset
   after the person had uploaded a picture (see "Object storage" below; the error log line
   `Avatar storage failed` has the S3 error code).
3. Once fixed, the next attempt finishes it; to retry at once, set `next_attempt_at = now()`
   for the row. The internal endpoints are idempotent, so retrying is always safe. Never
   delete a row by hand unless every step in `account_deletion_steps` has `done_at` set.
   `answered 404`: the service has no `DELETE /internal/users/{id}` (wrong URL or an old
   version); it is a failure, never "nothing to delete".

### LeaderboardConsumerDown (page)
community-service is meant to consume (`RABBITMQ_URL` set) but isn't connected; `/health`
shows `"consumer": "reconnecting"`. It retries by itself; events wait in the queue. Check RabbitMQ.

### CircleReportsOpen (warning)
Someone reported a circle or one of its members, and nobody has handled it. A person is waiting for
us to look; the alert stays until every report is handled. Switching `CIRCLES_ENABLED` off closes
people's own routes, but neither this alert nor the operator routes below.
1. As a `super_admin`: `GET /v1/admin/circles/reports` on the gateway.
   Open ones come first. `target_ref` is the membership, or the circle itself when it equals
   `circle_id`; `reported_user_id` is empty when it's about the circle or the account is gone. The
   reporter may have left or been removed since, so `circle_name` can be an older name.
2. Decide. To close the circle for everyone: `DELETE /v1/admin/circles/{circle_id}`.
3. `POST /v1/admin/circles/reports/{id}/handled`. This clears who reported and who was reported for
   good, so note what you need first, outside the logs and tickets that others can read.

### ServiceDown (page)
Prometheus can't scrape a service for 2 minutes: it's down or restarting in a loop.

### HighServerErrorRate (warning)
More than 5% of a service's requests return 5xx for 10 minutes. Check its logs and Sentry.

## Object storage (profile pictures)

Profile pictures ([ADR 0009](adr/0009-profile-pictures.md)) live in S3-compatible object
storage: SeaweedFS (`chrislusf/seaweedfs`, its S3 gateway) behind a small nginx
(`seaweedfs-s3-proxy.conf`) in the Docker stack (`seaweedfs` + `seaweedfs-proxy`, S3 on the
host at 127.0.0.1:8333) and on Kubernetes (`infra/k8s/base/seaweedfs.yaml`, a Deployment with
the `seaweedfs-data` PVC, containers `seaweedfs` and `s3-proxy`), any S3 in other environments.

- **Start-up** (`infra/k8s/base/seaweedfs-start.sh`, used by both): writes the S3 identities
  from the environment into `/tmp/seaweedfs/s3.json` (mode 0600, never committed; bucket, key
  and secret may use only `A-Z a-z 0-9 . _ ~ + = -`, anything else stops it with exit 64),
  hands `/data` to the `seaweed` user when it isn't theirs yet (compose), starts
  `weed server -s3`, then creates the bucket `ecorise-avatars` (idempotent) and marks itself
  ready (`/tmp/seaweedfs/ready`: the compose healthcheck and the readiness probe wait for it;
  auth-service starts after it in compose).
- **Access**: two identities. `anonymous` has `Read` on the bucket: anyone can GET an object by
  its key, but listing the bucket, listing buckets, PUT and DELETE are 403. `auth-service` has
  `Read`, `Write`, `List` on that bucket only (its key, `AVATAR_STORAGE_*`: compose dev
  defaults; Kubernetes: the `ecorise-storage` Secret from `infra/k8s/scripts/secrets.sh`). The
  bucket must hold nothing but pictures. To rotate the key, change it and restart both
  `seaweedfs` and auth-service.
- **Ports**: SeaweedFS's master 9333/19333, volume 8080/18080 and filer 8888/18888 listen on
  127.0.0.1 inside its container/pod. Its S3 gateway, 8334 and gRPC 18334 (no authentication;
  it can rewrite identities), listens on 127.0.0.1 in the Kubernetes pod (the proxy is a second
  container there) and, in compose, on the `storage` network (`internal: true`), where nothing
  but the proxy is: `seaweedfs` isn't on the default network, so no other container can even
  resolve it. Iceberg (8181), Lance (9101) and the embedded IAM API are switched off. Only the
  proxy's 8333 is reachable: it passes signed requests through
  and allows anonymous requests only to GET/HEAD `/<bucket>/avatars/<id>/<uuid>.webp` without a
  query (everything else anonymous, `?uploads`, `?location`, a bucket HEAD, listings, is 403).
  Compose publishes it on 127.0.0.1 only; on Kubernetes the `seaweedfs-ingress` NetworkPolicy
  admits only auth-service pods and the `ingress-nginx` namespace on 8333 (enforced only by a
  CNI that supports NetworkPolicy, e.g. `minikube start --cni=calico`). Check after a change:
  `netstat -ltn` in the `seaweedfs` container lists nothing but 8334/18334 (compose) beyond
  127.0.0.1, and the proxy is the only other member of `eco-rise_storage`
  (`docker network inspect eco-rise_storage`).
- **Restarts (compose)**: the proxy has its own container and finds `seaweedfs` by name per
  request (Docker DNS, `seaweedfs-s3-upstream-compose.conf`), so storage comes back on its own
  after `docker compose stop/start/restart seaweedfs`, a crash (`restart: unless-stopped`) or a
  recreate, without touching the proxy: measured 12-17 s, the time SeaweedFS takes to start;
  meanwhile the proxy answers 502 and uploads 503 `avatars_unavailable`. `docker kill` counts as
  a manual stop for Docker's restart policy: `docker compose start seaweedfs` after it. (The
  earlier `network_mode: service:seaweedfs` left the proxy in the old, dead network namespace
  until it was restarted too.)
- **Objects**: `avatars/<user_id>/<uuid>.webp`, 256x256 re-encoded WebP (about 5-30 KB each),
  never changed in place. `users.avatar_url` in the auth database points at each.
- **Back up** the SeaweedFS volume (`/data`: master, volume and filer metadata together; stop
  the container or snapshot the volume) together with the auth database: a restored database
  whose URLs point at missing objects shows broken pictures (people can upload again), and
  objects without a user are orphans. It holds personal data: backups must expire within the
  retention promised for deleted accounts, like database backups.
- **Down**: uploads and removals answer `503 avatars_unavailable`; everything else works, and
  pictures already uploaded stay visible while the S3 endpoint itself serves reads. Account
  deletions wait for storage in the outbox (`AccountDeletionsStuck` after an hour).
- **Memory** (auth-service): a PNG/WebP at `AVATAR_MAX_PIXELS_FULL_DECODE` peaks at about
  +40 MiB while it is decoded (a JPEG at `AVATAR_MAX_PIXELS` about +3 MiB), on a dedicated pool
  of `AVATAR_MAX_CONCURRENT` (2) threads; more wait up to 5 s, then 503 `avatars_busy`. Measured:
  40 parallel uploads +94 MiB at the peak, back to idle afterwards. That holds only with
  decoding on that pool and `MALLOC_ARENA_MAX=2` set for auth-service (compose and Kubernetes
  set it): glibc keeps freed memory per thread arena, and decoding on many threads once grew the
  process to 2.4 GiB for good. Keep the memory limit at least the idle size plus
  `AVATAR_MAX_CONCURRENT` x 50 MiB (Kubernetes: 384Mi with 2). Memory that grows with each burst
  of uploads and stays: check that both still hold. Uploads per person are limited to
  `AVATAR_UPLOAD_RATE_LIMIT` an hour (429; per process while Redis is away). Many `avatars_busy` in the logs or at the
  gateway: decoding is the bottleneck (known issue #19).
- **Orphans** (a replaced picture whose deletion failed) are swept by the person's next upload,
  removal or account deletion, which delete the whole `avatars/<user_id>/` prefix except the
  current picture. To list them, list `avatars/` with auth-service's key (any S3 client, e.g.
  `aws s3 ls --recursive --endpoint-url http://localhost:8333 s3://ecorise-avatars/avatars/`) and
  compare with the `avatar_url`s in the database.
- **Changing `AVATAR_PUBLIC_BASE_URL`** (a CDN, a new domain): existing `avatar_url`s keep the old
  prefix; update them in one statement (`UPDATE users SET avatar_url = replace(avatar_url, old, new)`).

## Error tracking (Sentry)

Set `SENTRY_DSN` (and optionally `SENTRY_TRACES_SAMPLE_RATE`) on a service to send unhandled
errors to Sentry, tagged with the service and `ENVIRONMENT`. The DSN comes from the environment
(Kubernetes secret), never from a committed file.

Events and traces carry no personal data and no ids of people or objects. `_scrub` builds each one
again from an allow-list, so anything it doesn't know is left out, and an event it can't scrub is dropped:

| Sent | Never sent |
| --- | --- |
| Exception types, stack traces (code lines, no variables) | Exception messages, also of chained exceptions |
| The log message's template (`Circle %s failed`; anything like an id in it becomes `*`) | Log parameters, the formatted text, `extra` |
| Route template and method (`/circles/{circle_id}`, or `unmatched`) | The path, query string, headers, cookies, body, IP |
| Outgoing calls: method, host, status | Their path and query |
| Database and Redis calls: the verb (`SELECT`, `GET`) and timing | The statement, key and parameters |
| The `service` tag, environment, runtime and package versions | Other tags and contexts, `user`, the text of breadcrumbs |

To find the request behind an event, look in the service's logs around its time: they have the message,
the ids and the `request_id`. Write log messages as literals with `extra`, never as f-strings; a test in
`services/common` checks it.

## Where alerts go

Locally, to MailHog. For a real environment, change the receiver in
`monitoring/alertmanager/alertmanager.yml` (Slack, email, PagerDuty...), keeping webhook URLs
and passwords in secret files (`*_file` options), not in the YAML.
