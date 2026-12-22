-- Baseline: the schema exactly as the last Alembic revision (20250214_000300) left it.
-- Databases created with Alembic are adopted with `flyway baseline -baselineVersion=1`;
-- new databases run this file. Do not edit: fix things in later versions.

CREATE TYPE user_role AS ENUM ('user', 'org_admin', 'super_admin');

CREATE TABLE users (
    id            uuid                        NOT NULL,
    email         varchar(255)                NOT NULL,
    password_hash varchar(255)                NOT NULL,
    display_name  varchar(255),
    roles         user_role DEFAULT 'user'    NOT NULL,
    is_active     boolean   DEFAULT true      NOT NULL,
    disabled      boolean   DEFAULT false     NOT NULL,
    created_at    timestamp DEFAULT now()     NOT NULL,
    updated_at    timestamp DEFAULT now()     NOT NULL,
    created_by    uuid,
    updated_by    uuid,
    CONSTRAINT users_pkey PRIMARY KEY (id)
);
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE INDEX ix_users_created_by ON users (created_by);
CREATE INDEX ix_users_updated_by ON users (updated_by);

CREATE TABLE refresh_tokens (
    id         uuid                    NOT NULL,
    jti        varchar(64)             NOT NULL,
    token_hash varchar(255)            NOT NULL,
    revoked    boolean DEFAULT false   NOT NULL,
    user_id    uuid                    NOT NULL,
    created_at timestamp DEFAULT now() NOT NULL,
    expires_at timestamp               NOT NULL,
    CONSTRAINT refresh_tokens_pkey PRIMARY KEY (id),
    CONSTRAINT uq_refresh_jti UNIQUE (jti),
    CONSTRAINT refresh_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX ix_refresh_tokens_jti ON refresh_tokens (jti);

CREATE TABLE audit_events (
    id              uuid                    NOT NULL,
    event_type      varchar(64)             NOT NULL,
    principal_id    uuid,
    principal_email varchar(255),
    ip_address      varchar(64),
    user_agent      varchar(255),
    success         boolean DEFAULT false   NOT NULL,
    details         json,
    created_at      timestamp DEFAULT now() NOT NULL,
    CONSTRAINT audit_events_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_audit_events_event_type ON audit_events (event_type);
CREATE INDEX ix_audit_events_principal_email ON audit_events (principal_email);
