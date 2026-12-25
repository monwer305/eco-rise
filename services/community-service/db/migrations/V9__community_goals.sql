-- Phase 3, community goal: one shared target for everyone ("together, 10,000 kg CO2 this
-- month"). Progress is never stored: it is summed from activity_daily_totals on read.
-- created_by is the admin's bare id (ADR 0007: admin provenance, kept on account deletion).
-- At most 366 days long (both ends count). Range types have a built-in GiST operator class, so the exclusion needs no btree_gist.
CREATE TABLE community_goals (
    id         uuid          PRIMARY KEY,
    title      varchar(80)   NOT NULL,
    metric     varchar(16)   NOT NULL,
    target     numeric(16,3) NOT NULL,
    starts_on  date          NOT NULL,
    ends_on    date          NOT NULL,
    created_by uuid          NOT NULL,
    created_at timestamptz   NOT NULL DEFAULT now(),
    updated_at timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT ck_community_goals_target_positive CHECK (target > 0),
    CONSTRAINT ck_community_goals_dates CHECK (ends_on >= starts_on AND ends_on - starts_on < 366),
    -- eco_common ImpactMetric: a new metric needs a migration here (and in activity_daily_totals)
    CONSTRAINT ck_community_goals_metric CHECK (metric IN ('co2_kg', 'water_l', 'waste_kg', 'trees')),
    CONSTRAINT ex_community_goals_no_overlap
        EXCLUDE USING gist (daterange(starts_on, ends_on, '[]') WITH &&)
);
CREATE INDEX ix_community_goals_ends_on ON community_goals (ends_on);
