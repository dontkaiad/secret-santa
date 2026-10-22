-- A participant is whoever the auth adapter says is one (an approved grant);
-- `profiles` only holds the card, created on the person's first visit.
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
-- one-to-one mapping; the CHECK forbids giving to yourself. No foreign keys:
-- the roster lives in the auth system, and a person who never opened the site
-- has no profile row but can still be drawn.
CREATE TABLE draw (
    giver_tg_id    BIGINT PRIMARY KEY,
    receiver_tg_id BIGINT NOT NULL UNIQUE,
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
-- Reminder de-duplication: "was this kind already delivered to this person?"
CREATE INDEX notify_log_kind_tg_id_idx ON notify_log (kind, tg_id);

-- Organizer actions. `detail` holds field names only, never card contents and
-- never who got whom.
CREATE TABLE admin_audit (
    id           BIGSERIAL PRIMARY KEY,
    admin_tg_id  BIGINT      NOT NULL,
    action       TEXT        NOT NULL
                 CHECK (action IN ('draw', 'draw_force', 'reset', 'edit_profile')),
    target_tg_id BIGINT,
    detail       TEXT        NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
