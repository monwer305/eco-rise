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
make monitoring-up   # Prometheus :9090, Alertmanager :9093, Grafana :3001 (no login, read-only)
make monitoring-check   # validate configs + unit-test the alert rules (also runs in CI)
```

Grafana opens on the **EcoRise overview** dashboard. Alerts are emailed to MailHog
(http://localhost:8025), so the whole path can be tried: for example, publish a malformed event
(`rabbitmqadmin publish exchange=eco.events routing_key=activity.completed payload=x` inside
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
| `ecorise_account_deletions_pending` | | Deleted accounts whose data activity- or leaderboard-service still has to delete (auth-service) |
| `ecorise_account_deletions_oldest_age_seconds` | | Age of the oldest waiting deletion; 0 when empty |
| `ecorise_account_deletions_requested_total` | | Accounts deleted by their owner |
| `ecorise_account_deletion_attempts_total` | service (`activity`, `leaderboard`), result (`done`, `failed`) | Calls asking a service to delete a person's data |
| `ecorise_leaderboard_consumer_enabled` | | 1 when `RABBITMQ_URL` is set |
| `ecorise_leaderboard_consumer_up` | | 1 while consuming from RabbitMQ |
| `ecorise_leaderboard_dead_letter_messages` | | Messages in `leaderboard_queue.dead` (read every 30 s) |
| `ecorise_leaderboard_events_total` | outcome (`applied`, `duplicate`, `retried`, `dead_lettered`, `invalid`) | Score events received |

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
leaderboard-service is down, or `INTERNAL_SECRET` differs between the two services.

### AccountDeletionsStuck (warning)
Someone deleted their account more than an hour ago (10 minutes in a row), but activity-service
or leaderboard-service still has their data: their logs, points or cheers. The account itself
is gone; this is a privacy promise (and GDPR) we're late on, not an outage. auth-service keeps
retrying (backoff up to `ACCOUNT_DELETION_RETRY_MAX_SECONDS`).
1. Look for `Account data not deleted everywhere yet, will retry` in the auth-service logs, or
   at the table: `SELECT user_id, requested_at, attempts, last_error, activity_done_at,
   leaderboard_done_at FROM account_deletions ORDER BY requested_at;` (auth database).
2. `... answered 401`: `INTERNAL_SECRET` differs between auth-service and that service.
   `ConnectError` / `not configured`: the service is down, or auth-service's
   `ACTIVITY_SERVICE_URL` / `LEADERBOARD_SERVICE_URL` is wrong or unset.
3. Once fixed, the next attempt finishes it; to retry at once, set `next_attempt_at = now()`
   for the row. Both internal endpoints are idempotent, so retrying is always safe. Never
   delete a row by hand unless both `*_done_at` columns are set.

### LeaderboardConsumerDown (page)
leaderboard-service is meant to consume (`RABBITMQ_URL` set) but isn't connected; `/health`
shows `"consumer": "reconnecting"`. It retries by itself; events wait in the queue. Check RabbitMQ.

### ServiceDown (page)
Prometheus can't scrape a service for 2 minutes: it's down or restarting in a loop.

### HighServerErrorRate (warning)
More than 5% of a service's requests return 5xx for 10 minutes. Check its logs and Sentry.

## Error tracking (Sentry)

Set `SENTRY_DSN` (and optionally `SENTRY_TRACES_SAMPLE_RATE`) on a service to send unhandled
errors to Sentry, tagged with the service and `ENVIRONMENT`. Personal data is not sent:
`send_default_pii` is off and request headers, cookies, bodies and query strings are stripped
before sending. The DSN comes from the environment (Kubernetes secret), never from a committed file.

## Where alerts go

Locally, to MailHog. For a real environment, change the receiver in
`monitoring/alertmanager/alertmanager.yml` (Slack, email, PagerDuty...), keeping webhook URLs
and passwords in secret files (`*_file` options), not in the YAML.
