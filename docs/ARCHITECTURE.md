# Architecture

## Components

| Component | Where | What it does |
|---|---|---|
| Single-page app | `frontend/src` | participant screens and the organizer page |
| HTTP API | `app/main.py`, `app/routes/` | `public.py` for participants, `admin.py` for the organizer |
| Auth adapter | `app/auth/` | who is calling, may they use the app, who is on the roster |
| Draw | `app/draw.py`, `app/draw_service.py` | a pure function, and the transaction around it |
| Cards and phases | `app/cards.py`, `app/phases.py` | when a card is complete; collecting, locked, drawn |
| Participant messages | `app/notify.py`, `app/reminders.py` | Telegram messages with a send log |
| Ops alerts | `app/alerts.py`, `app/admin_alerts.py` | failures and collection progress, to an ops chat |
| Static files | `app/static.py` | serves the built frontend with the Content Security Policy |
| Migrations | `migrations/`, `app/migrate.py` | applied by the container entrypoint before the app starts |

The container runs one uvicorn process. Inside it, besides the request handlers, are background
loops: fill-in reminders (every 5 minutes, when a notification bot and a lock time are set), and,
when ops alerts are configured, organizer progress messages and the check that a burst of server
errors is over (every minute).

The login service is **not** part of this repository. The default adapter only reads what such a
service produces: a cookie `hl_session`, signed with `itsdangerous` (`URLSafeTimedSerializer`, salt
`heylark.session`, payload `{"tg_id": <int>}`, valid 30 days) using the shared `SESSION_SECRET`.
Another scheme can be plugged in with `AUTH_ADAPTER=module.path:ClassName` (the four methods in
`app/auth/base.py`).

## Data flows

**A request.** The adapter reads the caller's Telegram id (otherwise 401) and checks access
(otherwise 403). Organizer routes also require the id to be in `ADMIN_TG_IDS`. A state-changing
request must carry the `Origin` of `SITE_URL` and a JSON body. One connection to the app database per
request, committed if the handler succeeds.

**Filling in a card.** `GET /api/me` creates a card on the first visit, empty apart from a name
if the adapter knows one. `PUT /api/me` changes
it until `PROFILES_LOCK_AT`; after that it answers 423. The organizer can correct a card at any time,
without being shown its contents.

**The draw.** `POST /api/admin/draw` reads the roster from the adapter and calls `run_draw`: lock the
`settings` row, check that the draw has not run and that the lock time has passed, make and verify
the pairs, refuse unfilled cards unless forced, write pairs and audit row, commit. Messages are then
sent by a background task of that request.

**After the draw.** `GET /api/giftee` returns the card of the caller's receiver, found by the
caller's id. `POST /api/giftee/sent` marks the gift sent, optionally with a tracking number and a
"where to pick it up" text, and messages the receiver. `GET /api/gift` tells the caller whether a gift
to them was sent, when, the tracking number and the pickup text. The parcel link points to a
third-party tracking site, is made from the tracking number alone (never the pickup text), and is
followed only on a click.

**Reset.** `POST /api/admin/reset` deletes the pairs and the send log of the draw, gift and organizer
messages, so a new draw starts clean.

## Database

No ORM. The roster is not stored here: it lives with the auth adapter, so `tg_id` columns have no
foreign keys, and a person who never opened the site can still be drawn.

| Table | Columns | Notes |
|---|---|---|
| `profiles` | `tg_id` (PK), `name`, `likes`, `dislikes`, `addr_fio`, `addr_country`, `addr_city`, `addr_zip`, `addr_line`, `addr_phone`, `updated_at` | one card per person |
| `draw` | `giver_tg_id` (PK), `receiver_tg_id` (unique), `gift_status` (`pending`/`sent`), `sent_at`, `tracking`, `pickup` | `CHECK (giver_tg_id <> receiver_tg_id)`; tracking is 1 to 120 characters or null; pickup is 1 to 200 characters or null |
| `settings` | `id` (always 1), `draw_done`, `drawn_at` | the row the draw locks |
| `notify_log` | `kind`, `tg_id` (together PK), `status`, `attempts`, `error`, `created_at`, `updated_at` | `status`: `sending`, `sent`, `failed`, `blocked`; `error` is a short code |
| `admin_audit` | `id`, `admin_tg_id`, `action`, `target_tg_id`, `detail`, `created_at` | `detail` is validated: field names or a count |
| `schema_migrations` | `name`, `applied_at` | applied migrations; an advisory lock guards the run |

With the default adapter, a second database holds `grants (tg_id, app, status)` and
`people (tg_id, display_name)`. The app only reads them.

## Decisions and trade-offs

**One worker.** The reminder and progress loops live inside the process, and so does the memory of
which ops alert went out recently. Several workers would each run every loop and each keep their own
memory. A friend group does not need more throughput. The cost: no parallelism across processes,
and a restart is a short outage. A `WEB_CONCURRENCY` above 1 logs a warning.

**One server.** The whole system is one container next to a PostgreSQL server and a reverse proxy.
That keeps deployment to "build, recreate, check health". The cost: no redundancy, and the server is
a single point of failure. Backups are the operator's job; nothing in this repository makes them.

**Two kinds of "do not send twice".**

* *Ops alerts about failures* are deduplicated in process memory: the same kind at most once per 15
  minutes. It is cheap and needs no database, which matters because "the database is down" is one of
  the things being reported. The cost: a restart forgets, so a restart loop alerts on every start.
* *Messages that must happen once* (to participants, and the organizer progress messages) are
  claimed in `notify_log` before sending. A restart finds the claim and stays quiet. The cost: if the
  process dies between the claim and the send, the row stays `sending` and the message is not repeated
  automatically (at most once). The organizer page counts such rows for participant messages, and for
  the draw and gift messages it can resend them on request, accepting a possible duplicate.

**Send after commit.** The draw is never rolled back because Telegram is unreachable. The cost: a
crash right after the commit leaves messages unsent until the organizer presses "resend".

**The draw is manual.** `DRAW_AT` only drives the countdown and a reminder to the organizer.

**Rules in two places.** The application checks the pairs, and the database constraints plus a final
query check what was actually written.

**Alerts carry no content.** They are built from counters, exception class names and route
templates. The cost: they say that something broke, not why; the container log is the next step.
