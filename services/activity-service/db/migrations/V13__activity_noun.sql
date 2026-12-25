-- What logs of an activity are called when counted ("38 of 100 bike rides"), written by admins:
--   {"one": "bike ride", "many": "bike rides"}   (eco_common/nouns.py)
-- NULL means none: the app says "times".
ALTER TABLE activities ADD COLUMN noun JSONB;
