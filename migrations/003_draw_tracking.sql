-- The giver may add a parcel tracking number when marking a gift as sent. It is kept on the giver's
-- own draw row, so it goes away with the row when the draw is reset (DELETE FROM draw) and is
-- never copied anywhere else.
-- Safe on a live database: a nullable column with no default is only a catalog change (no table
-- rewrite), and the CHECK passes for every existing row (they are all NULL). IF NOT EXISTS makes a
-- repeated run harmless.
ALTER TABLE draw ADD COLUMN IF NOT EXISTS tracking TEXT
    CHECK (tracking IS NULL OR char_length(tracking) BETWEEN 1 AND 120);
