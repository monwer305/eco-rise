-- Phase 4, circles: small private groups (ADR 0013). Only the circles module (app/circles/)
-- touches these tables. Removals, blocks, challenges, totals and reports come later.
CREATE TABLE circles (
    id                uuid        PRIMARY KEY,
    name              varchar(40) NOT NULL,
    time_zone         varchar(64) NOT NULL,   -- IANA name, fixed at creation
    counting_since    timestamptz,            -- null = numbers hidden, and nothing is counted
    invite_hash       varchar(64),            -- SHA-256 (hex) of the one active invite code
    invite_expires_at timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_circles_invite_hash UNIQUE (invite_hash),
    CONSTRAINT ck_circles_name_not_blank CHECK (btrim(name) <> ''),
    CONSTRAINT ck_circles_invite_complete CHECK ((invite_hash IS NULL) = (invite_expires_at IS NULL))
);

-- id is the member's public reference, random per membership; user_id never leaves the service.
CREATE TABLE circle_members (
    id               uuid        PRIMARY KEY,
    circle_id        uuid        NOT NULL,
    user_id          uuid        NOT NULL,
    role             varchar(16) NOT NULL,
    joined_at        timestamptz NOT NULL DEFAULT now(),
    consent_version  integer     NOT NULL,
    consented_at     timestamptz NOT NULL,
    show_pair_totals boolean     NOT NULL DEFAULT false,
    CONSTRAINT fk_circle_members_circle_id FOREIGN KEY (circle_id) REFERENCES circles (id) ON DELETE CASCADE,
    CONSTRAINT uq_circle_members_circle_id_user_id UNIQUE (circle_id, user_id),
    CONSTRAINT ck_circle_members_role CHECK (role IN ('owner', 'member'))
);
CREATE INDEX ix_circle_members_user_id ON circle_members (user_id);
-- At most one owner. Checked per statement: remove or demote the old owner before promoting.
CREATE UNIQUE INDEX uq_circle_members_one_owner ON circle_members (circle_id) WHERE role = 'owner';
