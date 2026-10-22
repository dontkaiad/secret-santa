-- Participants are the rows of `profiles`: a row is created on first visit.
CREATE TABLE profiles (
    tg_id        BIGINT PRIMARY KEY,
    name         TEXT        NOT NULL DEFAULT '',
    likes        TEXT        NOT NULL DEFAULT '',
    dislikes     TEXT        NOT NULL DEFAULT '',
    addr_fio     TEXT        NOT NULL DEFAULT '',
    addr_country TEXT        NOT NULL DEFAULT '',
    addr_city    TEXT        NOT NULL DEFAULT '',
    addr_zip     TEXT        NOT NULL DEFAULT '',
    addr_line    TEXT        NOT NULL DEFAULT '',
    addr_phone   TEXT        NOT NULL DEFAULT '',
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per (giver, receiver). The two UNIQUE constraints make the draw a
-- one-to-one mapping; the CHECK forbids giving to yourself.
CREATE TABLE draw (
    giver_tg_id    BIGINT PRIMARY KEY REFERENCES profiles (tg_id) ON DELETE RESTRICT,
    receiver_tg_id BIGINT NOT NULL UNIQUE REFERENCES profiles (tg_id) ON DELETE RESTRICT,
    gift_status    TEXT   NOT NULL DEFAULT 'pending'
                   CHECK (gift_status IN ('pending', 'sent')),
    sent_at        TIMESTAMPTZ,
    CHECK (giver_tg_id <> receiver_tg_id)
);

-- Single-row table; the draw runs once while draw_done is false.
CREATE TABLE settings (
    id         SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    draw_done  BOOLEAN     NOT NULL DEFAULT false,
    drawn_at   TIMESTAMPTZ
);
INSERT INTO settings (id) VALUES (1);

-- Delivery log of Telegram notifications (a user must press /start first).
CREATE TABLE notify_log (
    id         BIGSERIAL PRIMARY KEY,
    tg_id      BIGINT      NOT NULL,
    kind       TEXT        NOT NULL,
    ok         BOOLEAN     NOT NULL,
    error      TEXT        NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX notify_log_tg_id_idx ON notify_log (tg_id, created_at DESC);
