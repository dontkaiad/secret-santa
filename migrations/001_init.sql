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

-- One row per (kind, recipient): the row is CLAIMED ('sending') before the
-- message goes out, so a restart in the middle of a mailing never sends twice.
--   sending  claimed; outcome unknown (stays so if the process died mid-send)
--   sent     delivered
--   failed   transient failure (network, 5xx); retried up to a limit
--   blocked  permanent (no /start, bot blocked, chat not found); not retried
-- `error` holds a short code only, never a response body or a URL.
CREATE TABLE notify_log (
    kind       TEXT        NOT NULL,
    tg_id      BIGINT      NOT NULL,
    status     TEXT        NOT NULL CHECK (status IN ('sending', 'sent', 'failed', 'blocked')),
    attempts   INTEGER     NOT NULL DEFAULT 0,
    error      TEXT        NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (kind, tg_id)
);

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
