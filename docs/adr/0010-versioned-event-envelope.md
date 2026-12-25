# 0010. Events have one versioned envelope, schemas in eco_common, and a catalogue

- **Status:** Accepted. Migration progress (see `docs/events.md`): steps 1 and 2 have shipped,
  step 3 is to come.
- **Date:** 2026-12-23

## Context
Services exchange one event today: an activity was logged, sent by activity-service's award
outbox (`app/services/award_outbox.py`, `_send`) to leaderboard-service. Its shape is written
down four times, and the copies disagree:

| Where | Time field | Other differences |
| --- | --- | --- |
| RabbitMQ producer, `activity-service/app/services/message_bus.py` | `timestamp` | adds `"event": "activity.completed"` |
| HTTP fallback, `activity-service/app/services/leaderboard_client.py` | `occurred_at` | adds `"source": "activity_service"` |
| Consumer parser, `leaderboard-service/app/workers/rabbitmq.py` (`parse_message`) | `timestamp`, else `occurred_at` | ignores `event`; no `event_id` means a UUIDv5 of the body |
| HTTP endpoint, `leaderboard-service/app/schemas.py` (`ScoreUpdateRequest`) | `occurred_at` | `source` (max 64), `points >= 0` |

The common fields are `event_id` (the submission id, also the AMQP `message_id`), `user_id`,
`activity_id`, `points` and `impact` (ADR 0005). There is no schema version and no producer
name, and only the black-box suites check that producer and consumer agree. The routing key
(`activity.completed`) and exchange (`eco.events`, topic) are settings in both services; the
consumer's queue is `leaderboard_queue` with dead letters in `leaderboard_queue.dead`.

ADR 0005 expects more fields on this event (place, group, privacy) and leaves per-person time
zones as an open point that would travel the same way. Phase 4 adds a second consumer (notifications) and a second producer (the community side: cheers, circle goals). A
silent rename would dead-letter events, and losing one is a product bug (`docs/product.md`).

## Decision
- **One envelope for every event**, a JSON body on the topic exchange `eco.events`:
  ```json
  {"event_id": "uuid", "event_type": "activity.logged", "schema_version": 1,
   "occurred_at": "RFC 3339, UTC", "producer": "activity-service",
   "correlation_id": "request id or null", "data": {}}
  ```
  The routing key is `event_type`; the AMQP `message_id` is `event_id`.
- **`event_id` is stable and unique per fact** (the submission id for a log). Every consumer is
  idempotent by `event_id`: its own ledger (as `score_events`, ADR 0004) or an inbox table of
  processed ids.
- **Versioning.** Adding an optional field to `data` keeps `schema_version`; consumers ignore
  unknown fields. Removing, renaming or retyping a field, or making one required, is breaking:
  the producer publishes the new version alongside the old one until every consumer listed in
  the catalogue has moved, then stops the old one.
- **Schemas are code.** Each event's `data` is a Pydantic model in `eco_common/contracts/events/`
  (models only: no logic, no settings), with the envelope model next to it. A make target exports
  JSON Schema and one example per event to `contracts/events/`; CI fails on a breaking change
  against `develop`, as it does for `openapi.json` (`.github/scripts/event_contract_check.py`;
  rules and retiring a version: `docs/events.md`).
- **Contract tests.** A producer's test validates what it publishes against the schema; each
  consumer's test parses the committed examples.
- **Catalogue.** `docs/events.md` (to be created in PR 3 of the follow-up plan) lists every event: type, version, producer, consumers and their
  queues, what `event_id` means, the personal data it carries (today `user_id`), and how long
  dead letters are kept.
- **Transport.** Producers publish only through a transactional outbox. Each consumer owns a
  durable queue with its own dead-letter queue. RabbitMQ becomes required wherever more than one
  service runs; until the shared outbox work removes it, the HTTP fallback
  (`POST /internal/leaderboard/update`) is frozen: it gets no new fields.
- **Migrating today's event.** `activity.completed` becomes `activity.logged` v1:
  1. leaderboard-service learns to read the envelope (and still reads the flat body), and binds
     its queue to both `activity.completed` and `activity.logged`;
  2. activity-service publishes the envelope with routing key `activity.logged`, keeping the old
     flat fields at the top level for one release;
  3. only after every producer has stopped publishing `activity.completed` and the queues have
     drained, the flat fields go and the old binding is removed. Declaring the queue never removes
     a binding, so this is an explicit `queue.unbind(exchange, "activity.completed")` in the
     consumer's startup, or a manual step per broker
     (`rabbitmqadmin delete binding source=eco.events destination=leaderboard_queue
     destination_type=queue properties_key=activity.completed`). Legacy messages without
     `event_id` keep their UUIDv5 handling until then.

  Rollback: step 2 can be rolled back freely while both bindings exist. After the unbind, rolling
  activity-service back to a version that publishes `activity.completed` reaches no queue;
  `mandatory` makes those publishes fail, so awards stay in the outbox (backlog alert) until the
  binding is restored or the producer rolled forward. Nothing is lost, but nothing is counted.

## Alternatives considered
- **Avro or Protobuf with a schema registry.** Stronger tooling, but a new runtime dependency and
  service for a one-language team with a handful of events. Revisit for a non-Python consumer or
  high volume.
- **CloudEvents.** The same ideas (`id`, `type`, `source`, `time`). Not chosen only to keep our
  existing `event_id`/`occurred_at` names; adopt its JSON format if outside parties ever consume
  our events.
- **Keep implicit contracts and rely on the black-box suites.** They find a mismatch only after a
  full stack run, and never for a consumer they don't exercise.

## Consequences
- Adding an event means a model, an example, a catalogue row and a test on each side.
- eco_common gains a `contracts` package; changing it runs every service's tests, as intended.
- From step 3 on, the routing-key settings (`RABBITMQ_ROUTING_KEY`) are replaced by the event
  types each service produces or binds, in code next to the models. During steps 1 and 2 both
  services keep the setting.
- The HTTP award path stops being a second transport; at most it stays as a manual replay tool.
