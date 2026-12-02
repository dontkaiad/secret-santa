# secret-santa

A Secret Santa for a friend group, with a draw that **nobody can read, the organizer included**.

Everyone fills in a card (what they like, what they would rather not get, a shipping address). The
organizer presses one button, once. From then on each person sees exactly one thing: the card of the
person they give to. There is no screen, endpoint or log line that shows who gives to whom, to the
organizer or to anybody else.

The interface is in Russian. The code, the comments and these docs are in English.

## Stack

| Part | What |
|---|---|
| Backend | Python 3.12, FastAPI, a single uvicorn worker |
| Database | PostgreSQL 16 through `psycopg` 3 (no ORM, plain SQL, forward-only migrations) |
| Frontend | React 18 + Vite, plain CSS, self-hosted fonts, no UI framework |
| Auth | a pluggable adapter: a signed session cookie plus an "approved grants" table, or your own |
| Notifications | optional Telegram bot (draw done, reminders, "a gift was sent to you") |
| Packaging | multi-stage Docker image, `docker compose`, GitHub Actions (tests, secret scan, guarded deploy) |

## How the draw works

The draw is a pure function (`app/draw.py`) that takes the roster and returns pairs, plus a
transaction (`app/draw_service.py`) that writes them. Together they guarantee:

* **A permutation with no fixed points.** Everybody gives to exactly one person and receives from
  exactly one, and nobody gives to themselves.
* **No mutual pairs.** If A gives to B, then B does not give to A. Otherwise the two of them would
  know each other's giftee. For the same reason a draw needs at least three people.
* **Uniformly random among the valid ones.** Random shuffles are tried first (a shuffle is valid
  about one time in four or five), then a bounded randomized search takes over, so "no solution" is
  a fact and not a timeout. The randomness comes from the operating system (`SystemRandom`).
* **The database enforces the rules too**, so a bug in the application cannot break them:
  `giver` is the primary key and `receiver` is `UNIQUE` (a one-to-one mapping), a `CHECK` forbids
  giving to yourself, and a last query inside the transaction looks for mutual pairs in what was
  actually written and rolls everything back if it finds one.
* **One transaction, run once.** The draw takes a row lock on a single-row `settings` table, checks
  that it has not been run, writes the pairs and an audit row (which holds counters, never pairs),
  and commits. A failure at any step leaves nothing behind. A second press answers `already_done`.
* **Messages go out after the commit**, never inside the transaction. Each message is claimed in a
  `notify_log` row before it is sent, so a restart in the middle of a mailing never sends twice.

Tests cover all of it, including randomized property checks (2000 runs for every roster size from
3 to 30) and privacy tests that search every API answer, log line and ops alert for values that must
stay private.

## Security

* **Access only through grants.** A person can use the app only if the auth adapter says they are a
  participant. With the default adapter that means an approved row in a `grants` table of a separate
  auth database, which the app only ever reads. The roster the draw uses comes from the same place.
* **The API cannot show somebody else's card or pair.** `GET /api/giftee` has no id parameter: the
  only thing that decides whose giftee is returned is the session. `GET /api/gift` tells a receiver
  that a gift was sent, never by whom. The organizer's status endpoint returns counts, the roster
  and who has not filled in a card yet; no organizer endpoint returns pairs, and the organizer's
  "correct a card" form is write-only.
* **Writes are checked.** Every state-changing request needs the site's own `Origin` and a JSON
  body; API answers are `no-store`.
* **Content Security Policy.** `default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`.
  That forbids inline scripts and inline `style` attributes, and the frontend uses none (classes and
  CSS variables only; tests fail on a single `style` attribute). Fonts and images are served by the
  app itself, so nothing is loaded from another domain.
* **A small container.** Non-root user, read-only root filesystem, all capabilities dropped,
  `no-new-privileges`, the port published on localhost only.
* **Alerts without content.** The optional ops alerts carry counters, exception class names and
  route templates, never names, ids, addresses, pairs, tokens or exception messages.
* **CI guards.** Every push scans the whole git history for secrets, the image build checks that no
  secrets or VCS data ended up inside, actions are pinned by commit SHA, and the deploy key can run
  one command only.

One limit, stated plainly: all of this protects the application and its API. Whoever administers
the database server can still read the `draw` table, as with any application.

## Try it locally (demo mode)

You need Docker, Python 3.12 and Node 20. Nothing here touches the network except the local
database, and every person in it is made up.

```bash
# 1. a throwaway database
docker run -d --rm --name santa-demo-db -e POSTGRES_PASSWORD=demo -e POSTGRES_DB=santa \
  -p 127.0.0.1:5433:5432 postgres:16

# 2. the backend, with eight invented people (ids 1001-1008; 1001 is the organizer)
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL=postgresql://postgres:demo@127.0.0.1:5433/santa
python -m scripts.demo_seed
export AUTH_ADAPTER=dev ALLOW_DEV_AUTH=true ADMIN_TG_IDS=1001 EVENT_NAME="Demo Santa" \
  DEV_PARTICIPANTS=1001,1002,1003,1004,1005,1006,1007,1008
uvicorn app.main:create_app --factory --port 8000

# 3. the frontend, in a second terminal; DEMO_USER is who you are (1001 = organizer, 1002 = Boris, ...)
cd frontend && npm ci && DEMO_USER=1002 npm run dev      # http://localhost:5173
```

Stop with `docker stop santa-demo-db`. The seed refuses any database that is not on your machine or
that already holds other people's cards, and running it again resets the demo cards. Six of the
eight cards are complete and two are not, so the organizer screen shows both cases. The draw is
yours to run: open the app as `DEMO_USER=1001`, go to the organizer tab and press the button
(it asks for confirmation, and with unfilled cards it asks you to force it).

The `dev` adapter trusts an `X-User-Id` header, so anybody can pretend to be anybody. It refuses to
start without `ALLOW_DEV_AUTH=true`, and that setting is for your own machine only.

### Tests

```bash
docker run -d --rm --name santa-test-db -e POSTGRES_PASSWORD=test -e POSTGRES_DB=santa_test \
  -p 127.0.0.1:5434:5432 postgres:16
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:5434/santa_test pytest
cd frontend && npm test
```

The backend tests **drop and recreate the `public` schema** of `TEST_DATABASE_URL`, so point it at a
throwaway database only. CI fails if any test is skipped.

## Deploy

[`docs/DEPLOY.md`](docs/DEPLOY.md) is the full guide: the database roles, the server checkout, the
restricted CI key, the reverse proxy, the GitHub settings, rolling back. In short: a push to `main`
runs the tests, and only a green run on `main` deploys that exact commit over SSH, health-checks the
new container and keeps the previous image for a way back.

### Configuration

Everything comes from environment variables; [`.env.example`](.env.example) lists them all, with
comments. The ones you will touch first: `DATABASE_URL`, `AUTH_ADAPTER` and the settings of the
adapter you chose, `ADMIN_TG_IDS`, `SITE_URL`, `EVENT_NAME`, `BUDGET`, the timeline
(`PROFILES_LOCK_AT`, `DRAW_AT`, `GIFT_DEADLINE`) and `DISPLAY_TIMEZONE`. Notifications and ops alerts
stay off until their tokens are set.

`SANTA_PINNED_PAIRS` is an optional setting for pinned pairs, set only through the server's environment.

To bring your own login scheme, implement the four methods of `app/auth/base.py` and set
`AUTH_ADAPTER=module.path:ClassName`.

## Repository layout

```
app/                 FastAPI application
  draw.py              the draw: pure functions, no I/O
  draw_service.py      the draw as one transaction
  auth/                adapters: grants + signed cookie (default), dev, and the protocol
  routes/              participant API (public.py) and organizer API (admin.py)
  notify.py            Telegram notifications: claim, send, retry
  alerts.py            optional ops alerts
  static.py            serves the built frontend with the CSP
migrations/          forward-only SQL, applied when the container starts
frontend/            React + Vite single-page app and its tests
scripts/             demo_seed.py, list_participants.py, ops_test.py, CI helpers
tests/               backend tests against a real PostgreSQL
deploy/              the two scripts that run on the server during a deploy
docs/DEPLOY.md       deployment guide
.github/workflows/   tests (with the secret scan) and the guarded deploy
```

## License

[MIT](LICENSE) © 2026 Kai Lark
