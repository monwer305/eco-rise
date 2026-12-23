-- Favourite activities: each person's own ordered shortcuts to log (the app's quick log).
-- Personal data (ADR 0007): in GET /activities/my/export, deleted by DELETE /internal/users/{id}.
-- The API replaces the whole list at once (at most 12, PUT /activities/my/favourites); rows stay
-- while their activity is inactive (hidden, back when it's reactivated) and go with it when an
-- activity is deleted.
CREATE TABLE favourite_activities (
    user_id     uuid        NOT NULL,
    activity_id uuid        NOT NULL
        CONSTRAINT fk_favourite_activities_activity_id REFERENCES activities (id) ON DELETE CASCADE,
    position    integer     NOT NULL CONSTRAINT ck_favourite_activities_position CHECK (position >= 0),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_favourite_activities PRIMARY KEY (user_id, activity_id),
    CONSTRAINT uq_favourite_activities_user_position UNIQUE (user_id, position)
);

-- The cascade on activity deletion looks rows up by activity.
CREATE INDEX ix_favourite_activities_activity_id ON favourite_activities (activity_id);
