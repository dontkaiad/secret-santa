-- Where the receiver can pick the parcel up (a pickup point or an address), optional, typed by the giver
-- when marking a gift as sent. Kept on the giver's own draw row like `tracking`, so it goes away with the
-- row when the draw is reset (DELETE FROM draw) and is never copied anywhere else.
-- Safe on a live database: a nullable column with no default is only a catalog change (no table
-- rewrite), existing rows are not touched (they stay NULL) and the CHECK passes for all of them.
-- IF NOT EXISTS makes a repeated run harmless.
ALTER TABLE draw ADD COLUMN IF NOT EXISTS pickup TEXT
    CHECK (pickup IS NULL OR char_length(pickup) BETWEEN 1 AND 200);
