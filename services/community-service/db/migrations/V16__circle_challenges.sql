-- Phase 4, circles (ADR 0013): a goal the circle works on together, a number of logs of one
-- activity between two of its local midnights, and how far it got. No row says who made a
-- challenge or whose log it was. activity_id has no foreign key: activity-service owns the catalogue.
CREATE TABLE circle_challenges (
    id             uuid         NOT NULL,
    circle_id      uuid         NOT NULL,
    activity_id    uuid         NOT NULL,
    activity_title varchar(255) NOT NULL,
    target         integer      NOT NULL,
    starts_at      timestamptz  NOT NULL,
    ends_at        timestamptz  NOT NULL,
    cancelled_at   timestamptz,
    created_at     timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT circle_challenges_pkey PRIMARY KEY (id),
    CONSTRAINT fk_circle_challenges_circle_id
        FOREIGN KEY (circle_id) REFERENCES circles (id) ON DELETE CASCADE,
    CONSTRAINT ck_circle_challenges_target CHECK (target BETWEEN 1 AND 100000),
    CONSTRAINT ck_circle_challenges_dates CHECK (ends_at > starts_at)
);
CREATE INDEX ix_circle_challenges_circle_id_starts_at ON circle_challenges (circle_id, starts_at);

-- As circle_week_totals: added_on, the circle's local day the log was counted, decides who may see
-- it and is never returned. One column per eco_common ImpactMetric, like activity_daily_totals.
CREATE TABLE circle_challenge_totals (
    challenge_id uuid          NOT NULL,
    added_on     date          NOT NULL,
    logs         integer       NOT NULL,
    co2_kg       numeric(16,3) NOT NULL DEFAULT 0,
    water_l      numeric(16,3) NOT NULL DEFAULT 0,
    waste_kg     numeric(16,3) NOT NULL DEFAULT 0,
    trees        numeric(16,3) NOT NULL DEFAULT 0,
    CONSTRAINT circle_challenge_totals_pkey PRIMARY KEY (challenge_id, added_on),
    CONSTRAINT fk_circle_challenge_totals_challenge_id
        FOREIGN KEY (challenge_id) REFERENCES circle_challenges (id) ON DELETE CASCADE,
    CONSTRAINT ck_circle_challenge_totals_non_negative
        CHECK (logs >= 0 AND co2_kg >= 0 AND water_l >= 0 AND waste_kg >= 0 AND trees >= 0)
);
