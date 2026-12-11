# secret-santa

A self-hosted Secret Santa web app for a friend group, with a draw that the app shows to nobody, the
organizer included: each person sees only the card of the person they give to.

The interface is in Russian. The code and the documentation are in English.

## Screenshots

_Screenshots on demo data will be added here._

## Features

* A card per person: what they like, what they would rather not get, a shipping address.
* A countdown, and cards that become read-only at a set time.
* One-press draw by the organizer, with a warning about unfilled cards.
* "I sent the gift", with an optional tracking number and an optional "where to pick it up"; the receiver is told, without learning from whom.
* Telegram messages to participants: draw done, fill-in reminder, gift sent.
* Optional alerts to an ops chat: card collection progress and failures, as counters.
* An organizer page with counts, who has not filled in a card, and a write-only card correction form.

## Architecture

```mermaid
flowchart LR
    login["Login service with Telegram login<br/>(separate, not in this repo)"]
    browser["Browser<br/>React single-page app"]
    caddy["Caddy<br/>TLS reverse proxy"]
    app["FastAPI app<br/>one worker, also serves the built frontend"]
    db[("PostgreSQL<br/>cards, draw, send log")]
    auth[("Auth database<br/>who has access")]
    notify["Telegram notification bot"]
    ops["Telegram ops bot"]

    login -. "signed session cookie" .-> browser
    browser -->|HTTPS| caddy --> app
    app --> db
    app -->|read only| auth
    app --> notify -->|messages| people["Participants"]
    app -->|counters only| ops --> chat["Ops chat"]
```

Components, data flows, the database schema and the trade-offs are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Tech stack

| Part | What |
|---|---|
| Backend | Python 3.12, FastAPI, uvicorn |
| Database | PostgreSQL 16, `psycopg` 3, plain SQL, forward-only migrations |
| Frontend | React 18, Vite, plain CSS |
| Packaging and delivery | Docker, Docker Compose, GitHub Actions |
| In production | Caddy in front (configured on the server) |

## Quick start

You need Docker with Compose. This runs the app with eight invented people and no Telegram:

```bash
git clone <repository-url> secret-santa && cd secret-santa
docker compose -f docker-compose.demo.yml up --build
```

Open <http://localhost:5173>. You are participant 1002; start it with `DEMO_USER=1001` to be the
organizer and run the draw. The demo trusts a request header instead of a login, so it is for your
own machine only. More in [`docs/INSTALL.md`](docs/INSTALL.md).

## Deployment in production

The app runs in production at `santa.heylark.dev`, on a VPS behind Caddy, for a closed group of
friends. Access is by invitation only, with a Telegram login.

A push to `main` runs the tests; only a green run deploys that exact commit over SSH, with a key that
can run one command, then checks the new container's health and keeps the previous image for rolling
back. See [`docs/DEPLOY.md`](docs/DEPLOY.md).

## Run your own

You can fork this repository and host it on your own server and subdomain, not only on localhost:
[`docs/INSTALL.md`](docs/INSTALL.md) goes from a clean machine to a running app with Docker Compose.
The demo above needs no login. A real install does.

**No login service is included.** The app only reads a signed session cookie, so you need a login
service of your own that issues it. It has to:

1. Verify who the person is with Telegram. The app does not do this.
2. Set a cookie named `hl_session`, signed with `itsdangerous` `URLSafeTimedSerializer` using the
   same `SESSION_SECRET` as the app and the salt `heylark.session`, with the payload
   `{"tg_id": <integer>}`. The app rejects a signature older than 30 days.
3. Make the browser send that cookie to the app: for example, run both on subdomains of one domain
   and set the cookie for the parent domain (with `HttpOnly`, `Secure` and `SameSite=Lax`).
4. Answer at `LOGIN_URL`. Signed-out visitors are sent there with `?next=<the address they came
   from>`. Send them back after checking that `next` is your own site.

A valid cookie only says who somebody is. Whether they may play is a separate `approved` row in the
`grants` table, with names in `people`: your login service or you maintain them. The steps are in
[`docs/INSTALL.md`](docs/INSTALL.md#real-install). If you would rather use another scheme, write an
adapter (`app/auth/base.py`) instead.

For automated deploys, [`docs/DEPLOY.md`](docs/DEPLOY.md) and the scripts in `deploy/` follow the
author's server: `docker-compose.heylark.yml` joins an existing Docker network where PostgreSQL and
Caddy already run. Change the network name there to yours. In a fork, the *Deploy* workflow fails
until you set its secrets; remove it if you do not want it.

## Security model

* **Access by allow list.** Only people the auth adapter approves can use the app. By default that is
  an `approved` row in a `grants` table of a separate database, which the app only reads. The same
  list is the roster for the draw.
* **Your own card and your giftee's, no other.** The endpoint that returns a giftee takes no id: the
  session decides. A receiver learns that a gift was sent, never by whom. No organizer endpoint
  returns pairs or card contents. Participants do see each other's names and whether each card is
  filled in.
* **What is stored:** the card (name, likes, dislikes, address, phone), the pairs, gift status,
  tracking number and pickup place, a log of which message was sent to which Telegram id, and an organizer audit log
  with field names and counts. The app does not encrypt these columns.
* **What the app does not put in its logs and alerts:** names, addresses, card contents, pairs,
  tracking numbers, pickup places and tokens. The web server's access log does record request paths and client
  addresses, and one path, the organizer's card correction, contains a participant's id.
* **Browser side:** state-changing requests need the site's own `Origin` and a JSON body, API answers
  are `no-store`, and a Content Security Policy forbids inline scripts and styles.
* **Container:** non-root user, read-only filesystem, all capabilities dropped.

**The limit:** this protects the application and its API. Whoever administers the server or the
database can read the tables, the draw included.

## How the draw works

1. The roster is shuffled into an order of receivers, using the operating system's random generator.
2. A shuffle is rejected if somebody would give to themselves, or if two people would give to each
   other (each of them would then know who their own Santa is). So at least three people are needed.
3. Shuffles repeat until one passes. If none does after many tries, a bounded randomized search
   looks for a valid arrangement.
4. The pairs are written in one database transaction that first locks a single settings row and
   checks that the draw has not been run. If any step fails, nothing is written.
5. The database enforces the shape as well: one row per giver, a unique receiver, no giving to
   yourself, and a last query for mutual pairs before the commit.
6. Messages are sent after the commit.

The draw runs once. The organizer can explicitly reset it, which deletes all pairs.

## Testing

779 backend tests (pytest, against a real PostgreSQL) and 251 frontend tests (Vitest) at the time of
writing. You need Python 3.12, Node 20 and Docker:

```bash
docker run -d --rm --name santa-test-db -e POSTGRES_PASSWORD=test -e POSTGRES_DB=santa_test \
  -p 127.0.0.1:5434:5432 postgres:16
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:5434/santa_test pytest
(cd frontend && npm ci && npm test)
```

The backend tests **drop and recreate the `public` schema** of `TEST_DATABASE_URL`: use a throwaway
database only. CI fails if a test is skipped, and also scans the git history for secrets.

## License

[MIT](LICENSE) © 2026 Kai Lark
