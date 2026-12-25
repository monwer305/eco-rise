-- What logs of the challenge's activity are called when counted, copied with its title when the
-- challenge is created: {"one": "bike ride", "many": "bike rides"} (eco_common/nouns.py).
-- NULL: the activity had none then, or the challenge is older than this column.
ALTER TABLE circle_challenges ADD COLUMN activity_noun JSONB;
