# Event catalogue

Every event services exchange, per [ADR 0010](adr/0010-versioned-event-envelope.md). Adding or
changing an event means: a model in `services/common/eco_common/contracts/events/`, its entry in
`EVENT_MODELS` and an example in `eco_common/contracts/export.py`, `make event-schemas`, a row
here, and a contract test on each side.

## Envelope

Every event is one JSON object on the topic exchange `eco.events`
([`contracts/events/envelope.schema.json`](../contracts/events/envelope.schema.json)):

| Field | Type | Meaning |
| --- | --- | --- |
| `event_id` | UUID | Stable and unique per fact; also the AMQP `message_id`. Consumers deduplicate on it |
| `event_type` | string | `<entity>.<past-tense verb>`, e.g. `activity.logged`; also the routing key |
| `schema_version` | integer >= 1 | Version of `data` for this `event_type` |
| `occurred_at` | RFC 3339 with a zone | When the fact happened; producers send UTC (`...Z`) |
| `producer` | string | Sending service, e.g. `activity-service` |
| `correlation_id` | string or null | Request id that caused the event (optional) |
| `data` | object | The payload, per type and version |

Consumers ignore fields they don't know, at both levels. Adding an optional field to `data` keeps
the version; removing, renaming or retyping a field, or making one required, is a new version,
published next to the old one until every consumer below has moved.

In Python: `from eco_common.contracts.events import ActivityLoggedV1Event`;
`event.model_dump(mode="json")` is the body, `Model.model_validate(body)` parses one.

### Breaking-change check

On a pull request CI compares the schemas in `contracts/events/` with the base branch's
(`.github/scripts/event_contract_check.py`). New events and versions are free. An existing schema
may only gain optional properties (in an object that accepts unknown fields) or change annotations
(`title`, `description`, `examples`, `$comment`). Everything else needs a new version, looser
limits too, because both sides parse these models. A JSON Schema keyword the script hasn't been
taught also fails.

To retire a version, once every consumer in the table below has moved, its producer has stopped
sending it and the queues have drained: remove it from `EVENT_MODELS` and `EXAMPLES`, run
`make event-schemas`, and add it to
[`contracts/events/retired.json`](../contracts/events/retired.json) in the same pull request.
Each entry is `{"event": "activity.logged", "version": 1, "reason": "..."}`, reason required; keep
it, so the version number isn't reused. The envelope can't be retired.

## Events

| Event | Version | Producer | Consumers (queue, dead letters) | `event_id` is | Personal data | Schema, example |
| --- | --- | --- | --- | --- | --- | --- |
| `activity.logged` | 1 | activity-service (award outbox) | leaderboard-service (`leaderboard_queue`, `leaderboard_queue.dead`) | the submission id | `user_id`, `done_at` | [schema](../contracts/events/activity.logged.v1.schema.json), [example](../contracts/events/activity.logged.v1.example.json) |

### `activity.logged` v1

A person logged an activity. Every log is one event, also when it earns 0 points: the shared
counters are built from them ([ADR 0005](adr/0005-shared-impact-counters.md)).

| `data` field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `user_id` | UUID | yes | Who logged it |
| `activity_id` | UUID | yes | The catalogue activity |
| `points` | integer >= 0 | yes | Points awarded |
| `impact` | object of metric -> number >= 0 | no (`{}`) | This log's impact per `eco_common.enums.ImpactMetric`; unknown metrics are ignored by consumers |
| `done_at` | RFC 3339 with a zone, or null | no (`null`) | When the person did it, in UTC, from what their app reported (`done_seconds_ago` on the log). Null or absent means unknown: don't assume `occurred_at` |

The envelope's `occurred_at` is when activity-service accepted the log; limits and the shared
day counters go by it. `done_at` can be up to 35 days earlier, and equals it for a log reported as
done just now. leaderboard-service ignores it.

**Status: migrating.** ADR 0010's steps move the legacy flat body below to this envelope (consumer
first, then producer, then dropping the flat fields and the old binding).

- Step 1 (consumer) has shipped: leaderboard-service reads both the envelope and the flat body
  (`app/workers/rabbitmq.py`, `parse_message`), mapping both to the same score update, and binds
  `leaderboard_queue` to both `activity.completed` (setting `RABBITMQ_ROUTING_KEY`) and
  `activity.logged`. The queue's arguments are unchanged. A message with `event_type` or
  `schema_version` is read as an envelope (also with the flat fields next to it, step 2); an
  unknown type or version is dead-lettered, never retried. The envelope's `event_id` is the id
  the flat body carries, so a log delivered in both forms counts once.
- Step 2 (producer) has shipped: activity-service's award outbox publishes `activity.logged` v1
  with routing key `activity.logged` (setting `RABBITMQ_ROUTING_KEY`), built with
  `ActivityLoggedV1Event` (`app/services/message_bus.py`, `build_activity_logged`). For one
  release the body also keeps the legacy flat fields at the top level, with the same values as
  `data` (`event`, `event_id`, `user_id`, `activity_id`, `points`, `impact`, `timestamp`).
  `correlation_id` is the request id (`X-Request-ID`, `eco_common.request_id`) of the submission
  that logged the activity: the award outbox stores it with the award (`award_outbox.correlation_id`)
  and the worker sends it later; it is `null` for an award written outside a request. The flat
  fields and the HTTP fallback body (frozen) carry neither it nor `done_at`. The
  `activity.completed` binding stays until step 3, so rolling step 2 back is safe.
- Step 3 (drop the flat fields, unbind `activity.completed`) is still to come.

## Legacy: `activity.completed` (flat body, no version)

No longer published on its own since step 2 (its fields ride along in the envelope until step 3);
queues may still hold older messages, so consumers keep reading it.

```json
{"event": "activity.completed", "event_id": "<submission id>", "user_id": "...",
 "activity_id": "...", "points": 10, "impact": {"co2_kg": 0.8}, "timestamp": "<ISO 8601>"}
```

Its `user_id`, `activity_id`, `points` and `impact` are the same as in `activity.logged` v1's `data`, so
`ActivityLoggedV1.model_validate(flat_body)` reads what the producer sent before step 2. Older flat bodies
may lack `activity_id` (before ADR 0005) or carry impact the strict model rejects, so until the
flat body is retired a consumer keeps its lenient legacy parser for flat bodies
(leaderboard-service's `parse_message`: `activity_id` optional, `clean_impact`). A flat body is not a valid envelope (no
`event_type`, `schema_version`, `producer`), which is how a consumer tells them apart. Messages
without `event_id` get a UUIDv5 of the body in leaderboard-service until the flat body is retired.
The HTTP fallback (`POST /internal/leaderboard/update`, `occurred_at` and `source` instead of
`timestamp` and `event`) is frozen: no new fields.

## Dead letters

A message a consumer can never apply (invalid, or failing twice) goes to that consumer's
`<queue>.dead`. Dead-letter queues have no TTL: messages stay until an operator handles them
(alert and runbook: `docs/operations.md`, `ecorise_leaderboard_dead_letter_messages`). They hold
personal data (`user_id`), so handle them promptly: account deletion does not reach them yet
(`docs/known-issues.md`).
