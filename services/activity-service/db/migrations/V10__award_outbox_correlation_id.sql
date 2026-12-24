-- The request id (X-Request-ID, eco_common.request_id) of the submission that created the award.
-- The worker sends the award after the request, so it keeps the id here and publishes it as the
-- activity.logged envelope's correlation_id (docs/events.md). Null for awards written outside a
-- request and for rows written before this migration. Not personal data: a random id, and the row
-- goes with the person's other awards on account deletion (ADR 0007).
-- At most 128 characters, the request-id rule (also the envelope's max_length).
ALTER TABLE award_outbox ADD COLUMN correlation_id text
    CONSTRAINT ck_award_outbox_correlation_id_length CHECK (char_length(correlation_id) <= 128);
