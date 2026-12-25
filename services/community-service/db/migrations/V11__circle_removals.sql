-- Phase 4, circles (ADR 0013): who an owner removed.
-- name_then is the name as the owner saw it at that moment, never looked up again.
CREATE TABLE circle_removals (
    id          uuid         PRIMARY KEY,
    circle_id   uuid         NOT NULL,
    circle_name varchar(40)  NOT NULL,   -- as it was then: they don't follow the circle afterwards
    user_id     uuid         NOT NULL,
    name_then   varchar(255),
    removed_at  timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT fk_circle_removals_circle_id FOREIGN KEY (circle_id) REFERENCES circles (id) ON DELETE CASCADE,
    CONSTRAINT uq_circle_removals_circle_id_user_id UNIQUE (circle_id, user_id)
);
CREATE INDEX ix_circle_removals_user_id ON circle_removals (user_id);
