# Installation

Two ways to run it: a **demo** with invented data, and a **real install** for your own group. Both
need only `git` and Docker with the Compose plugin. All values in `<angle brackets>` are yours.

```bash
git clone <repository-url> secret-santa && cd secret-santa
```

## Demo

```bash
docker compose -f docker-compose.demo.yml up --build
```

Open <http://localhost:5173>. The first build takes a few minutes. It starts PostgreSQL, the app with
eight invented people (ids 1001 to 1008, six cards complete and two not) and a web server for the
page. There is no Telegram and no login: you are whoever `DEMO_USER` says.

```bash
DEMO_USER=1001 docker compose -f docker-compose.demo.yml up -d     # the organizer; then reload the page
DEMO_USER=1005 docker compose -f docker-compose.demo.yml up -d     # somebody else
docker compose -f docker-compose.demo.yml down -v                  # stop and delete the demo data
```

To run the draw: as the organizer, open the organizer tab and press the button. Two cards are not
filled in, so it asks you to force it. Restarting the demo resets the eight cards, not the draw.

Optional settings: `DEMO_PORT` (default 5173), and `DEMO_LOCK_AT`, `DEMO_DRAW_AT`,
`DEMO_GIFT_DEADLINE` to see countdowns, as ISO 8601 with a timezone
(`DEMO_LOCK_AT=2027-12-20T12:00:00+03:00`). With a lock time set, the draw works only after it.

The demo trusts a request header, so anyone who can reach it can be anyone. It listens on
`127.0.0.1` only. Never put it on a server.

## Real install

### Before you start: sign-in

**No login service ships with this repository.** The default adapter expects one of your own that
signs a session cookie after a Telegram login (the cookie format is in
[`ARCHITECTURE.md`](ARCHITECTURE.md#components)), on a domain that shares cookies with the app.
Alternatively write an adapter for your own scheme (`app/auth/base.py`) and set
`AUTH_ADAPTER=module.path:ClassName`; the module has to be inside the image.

### 1. Settings

```bash
cp .env.example .env && chmod 600 .env
openssl rand -hex 24      # run twice: one for POSTGRES_PASSWORD, one for SESSION_SECRET
```

Fill in `.env`. With the bundled database and the default adapter:

```
POSTGRES_PASSWORD=<random hex>
AUTH_DATABASE_URL=postgresql://santa:<the same password>@db:5432/auth
AUTH_APP_NAME=santa
SESSION_SECRET=<random hex, the same value your login service signs with>
LOGIN_URL=<address of your login page>
SITE_URL=<the exact address people open, with https://>
ADMIN_TG_IDS=<your Telegram id>
```

| Variable | Needed | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | with the bundled database | its password |
| `DATABASE_URL` | for an external database | otherwise leave empty |
| `AUTH_ADAPTER` | no | `heylark` (default), `dev` (local only) or `module.path:ClassName` |
| `AUTH_DATABASE_URL`, `AUTH_APP_NAME`, `SESSION_SECRET` | default adapter | who has access, and the cookie key |
| `LOGIN_URL` | recommended | where signed-out visitors are sent |
| `SITE_URL` | yes | the only accepted `Origin`; without it nothing can be saved |
| `ADMIN_TG_IDS` | yes | organizers, comma separated; each also needs access |
| `NOTIFY_BOT_TOKEN` | no | the bot that messages participants |
| `TG_LOG_BOT_TOKEN`, `TG_LOG_CHAT_ID`, `TG_LOG_THREAD_SANTA` | no | ops alerts |
| `EVENT_NAME`, `BUDGET` | no | shown in the interface |
| `PROFILES_LOCK_AT` | **set it** | cards lock; the draw is possible only after it |
| `DRAW_AT`, `GIFT_DEADLINE` | no | countdowns |
| `REMINDER_HOURS_BEFORE_LOCK` | no | default 48 |
| `DISPLAY_TIMEZONE` | no | IANA name, default `Europe/Moscow` |
| `APP_PORT` | no | port on localhost, default 8000 |

**Dates** are ISO 8601 **with a timezone**, for example:

```
PROFILES_LOCK_AT=2027-12-20T12:00:00+03:00
DRAW_AT=2027-12-21T19:00:00+03:00
GIFT_DEADLINE=2027-12-28T23:59:00+03:00
```

### 2. Participants

With the default adapter, a participant is an `approved` row in `grants`; names come from `people`.
Both tables are required. Normally your login service owns them. To create them in the bundled
database:

```bash
docker compose up -d --wait db             # --wait: until the database accepts connections
docker compose exec db createdb -U santa auth
docker compose exec -T db psql -U santa -d auth <<'SQL'
CREATE TABLE grants (tg_id BIGINT NOT NULL, app TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY (tg_id, app));
CREATE TABLE people (tg_id BIGINT PRIMARY KEY, display_name TEXT);
SQL
```

Add each person, yourself included (`app` must equal `AUTH_APP_NAME`):

```bash
docker compose exec -T db psql -U santa -d auth <<'SQL'
INSERT INTO grants VALUES (<telegram id>, 'santa', 'approved');
INSERT INTO people VALUES (<telegram id>, '<name>');
SQL
```

At least three participants are needed for a draw. The roster is read live: nothing to restart.
This quick setup lets the app connect as the database owner; for a shared server give it a read-only
role, as in [`DEPLOY.md`](DEPLOY.md).

### 3. Start

```bash
docker compose up -d --build
docker compose ps                          # santa becomes "healthy" within a minute
curl http://127.0.0.1:8000/health          # {"status":"ok"}
docker compose exec santa python -m scripts.list_participants
```

The last command lists who has access and whose card is complete.

The app listens on `127.0.0.1` only. Put a reverse proxy with TLS in front of it; with Caddy:

```
<your domain> {
    reverse_proxy 127.0.0.1:8000
}
```

### 4. Telegram

Create a bot, put its token in `NOTIFY_BOT_TOKEN`, and ask every participant to press **Start** in it:
a bot cannot write to someone who has not. The organizer page shows who could not be reached.

### Changing settings, updating, backups

* After editing `.env`: `docker compose up -d --force-recreate` (`restart` does not re-read it).
* Updating: `git pull && docker compose up -d --build`. Migrations run on start.
* Backups are not automated here: `docker compose exec db pg_dump -U santa santa > santa.sql` makes a
  dump. It contains addresses and the draw, so keep it somewhere private.
