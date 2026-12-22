-- Baseline: the schema exactly as the last Alembic revision (c61ef9207f1f) left it.
-- Databases created with Alembic are adopted with `flyway baseline -baselineVersion=1`;
-- new databases run this file. Do not edit: fix things in later versions.

CREATE TYPE logaction AS ENUM ('CREATED', 'UPDATED', 'APPROVED', 'REJECTED');

CREATE TABLE activities (
    id              uuid                    NOT NULL,
    title           varchar(255)            NOT NULL,
    description     varchar,
    category        varchar(64)             NOT NULL,
    points          integer                 NOT NULL,
    image_url       varchar,
    is_active       boolean DEFAULT true    NOT NULL,
    created_at      timestamp DEFAULT now() NOT NULL,
    updated_at      timestamp DEFAULT now() NOT NULL,
    created_by      uuid                    NOT NULL,
    updated_by      uuid                    NOT NULL,
    metadata_schema json,
    scoring_rule    json,
    CONSTRAINT activities_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_activities_category ON activities (category);
CREATE INDEX ix_activities_created_by ON activities (created_by);
CREATE INDEX ix_activities_updated_by ON activities (updated_by);
CREATE UNIQUE INDEX uq_activities_title_lower ON activities (lower(title));

CREATE TABLE user_activities (
    id            uuid                    NOT NULL,
    user_id       uuid                    NOT NULL,
    activity_id   uuid                    NOT NULL,
    proof_url     varchar,
    notes         varchar,
    earned_points integer,
    created_at    timestamp DEFAULT now() NOT NULL,
    attributes    json,
    CONSTRAINT user_activities_pkey PRIMARY KEY (id),
    CONSTRAINT user_activities_activity_id_fkey FOREIGN KEY (activity_id) REFERENCES activities (id) ON DELETE CASCADE
);
CREATE INDEX ix_user_activities_activity_id ON user_activities (activity_id);
CREATE INDEX ix_user_activities_user_id ON user_activities (user_id);

CREATE TABLE activity_logs (
    id               uuid                    NOT NULL,
    user_activity_id uuid                    NOT NULL,
    action           logaction               NOT NULL,
    actor_id         uuid                    NOT NULL,
    comment          varchar,
    "timestamp"      timestamp DEFAULT now() NOT NULL,
    CONSTRAINT activity_logs_pkey PRIMARY KEY (id),
    CONSTRAINT activity_logs_user_activity_id_fkey FOREIGN KEY (user_activity_id) REFERENCES user_activities (id) ON DELETE CASCADE
);
