# Deploying

Nothing in this repository contains a real host, address, key or password. Everything
below uses placeholders in `<angle brackets>`.

## How a deploy works

```
push to main ──► workflow "Tests" (backend, frontend, image, secret scan)
                      │ green, and only on main
                      ▼
              workflow "Deploy"  (one at a time)
                      │  ssh, dedicated key, pinned host key:  "deploy <tested commit sha>"
                      ▼
   server: deploy/server-entry.sh      (the only thing this key can run)
        - fetch, accept only a commit that is on origin/main and not older than the deployed one
        - check out exactly that commit
        └► deploy/remote-deploy.sh
              - look at the health of container `santa` (before)
              - keep the current image as secret-santa:previous (only if it is healthy)
              - docker compose ... build santa
              - docker compose ... up -d --force-recreate --no-deps santa
              - wait for healthy (default 90 s), then probe /health once more (after)
              - red build with the last log lines and the way back if it never gets healthy
   then server-entry.sh sends one line to the ops chat: deployed, or failed at <step>
```

* Only the `santa` container is rebuilt and recreated. Other containers, the shared
  network, the database and the reverse proxy are never touched.
* Migrations run when the container starts (`app/migrate.py`, before the app). A failed
  migration stops the container loudly; it never serves on a broken schema.
* `docker compose restart` does **not** re-read `env_file`. After editing `.env` run
  `docker compose -f docker-compose.yml -f docker-compose.heylark.yml up -d --force-recreate santa`
  (a deploy does this anyway).
* The app runs **one** uvicorn worker on purpose: reminders and the mail-out live inside the
  process. Do not raise the worker count.
* **In production `PROFILES_LOCK_AT` is mandatory.** Without it cards never lock and the draw
  can run at any moment (the app logs a warning at start). It is only optional for local use.
* **Dates are shown in one zone, `DISPLAY_TIMEZONE`** (optional, default `Europe/Moscow`,
  labelled "МСК"; any other IANA name is labelled with its short name, e.g. `GMT+9`). Everyone
  sees the same date and time whatever their browser's zone is. It is checked at start: a wrong
  name stops the container with `Santa did not start: DISPLAY_TIMEZONE must be an IANA
  timezone name ...` and no traceback. The `*_AT` / `GIFT_DEADLINE` values keep their own
  offsets and the countdown runs from the server clock, so this setting only changes how a
  moment is written for people: on the page and in the Telegram lock reminder (`01.12.2026 15:00 МСК`).
  API answers and logs keep UTC.
* **Tracking number** (optional, typed by the giver in the "I sent the gift" dialog, up to 120
  characters of plain text). It lives only in `draw.tracking` on the giver's own row (migration
  `003`: a nullable column with no default, safe on a live database, and code from before it
  simply ignores it), so a draw reset removes it with the row. The receiver gets it in the Telegram
  "gift sent" message (plain text, no `parse_mode`, never the giver's name); the giver sees what they
  typed on their own screen. It is not in any admin answer, `admin_audit`, `notify_log`, ops alert,
  log line or error text. Nothing to configure. It is set once, with the first press of the button.
  The giver's screen has a "check the parcel" link, and the bot message has a second line with the same
  link, to `https://t.17track.net/ru#nums=<number>` (the number only percent-encoded; the template is one
  constant in `frontend/src/trackingLink.js` and one in `app/notify.py`, a test keeps them equal). It opens
  on a click only: neither the site nor the app ever contacts 17track, and the CSP is unchanged.
  The receiver also sees a "a gift was sent to you" block on the home screen (date, number, copy, parcel
  link), fed by `GET /api/gift`: it finds the row by `receiver_tg_id` = the session's user and returns only
  `{sent, sent_at, tracking, pickup}`, never the giver or anything pointing at them; before the draw and
  before the gift is sent it is `{false, null, null, null}` for everyone, so the block simply does not exist.
* **Pickup place** ("where to pick it up": a pickup point or an address; optional, typed by the giver in the
  same dialog, up to 200 characters of plain text, same character rules as the tracking number). It lives
  only in `draw.pickup` on the giver's own row (migration `004`: a nullable column with no default, safe
  on a live database, existing rows stay NULL, and code from before it simply ignores it), so a draw reset
  removes it with the row. The receiver gets it as a separate line, "Где забирать: ...", in the Telegram
  "gift sent" message and in the "a gift was sent to you" block; the giver sees what they typed on their own
  screen. It is plain text and never part of the 17track link (only the tracking number is). Like the
  tracking number, it is not in any admin answer, `admin_audit`, `notify_log`, ops alert, log line or error
  text. Nothing to configure.

## One-time setup

### 1. Databases and roles (shared PostgreSQL)

Run as a superuser, with passwords from a password manager (`<...>` = generate your own):

```sql
-- the app's own database and role
CREATE ROLE santa LOGIN PASSWORD '<app password>';
CREATE DATABASE santa OWNER santa;
```

For reading *who may play* from the shared auth database use a **read-only** role, not a
shared admin user. The app only ever runs `SELECT` on `grants` and `people`:

```sql
CREATE ROLE santa_auth LOGIN PASSWORD '<read-only password>';
GRANT CONNECT ON DATABASE <auth database> TO santa_auth;
\c <auth database>
GRANT USAGE ON SCHEMA public TO santa_auth;
GRANT SELECT ON TABLE grants, people TO santa_auth;
```

Check it cannot write: `psql ... -U santa_auth -c "DELETE FROM grants"` must say *permission denied*.
Add the players as grants with `app = <AUTH_APP_NAME>` (status `approved`); a participant *is* a grant.

### 2. The checkout on the server, with a read-only GitHub key that lives only there

```bash
ssh-keygen -t ed25519 -N "" -C "secret-santa server, read-only" -f ~/.ssh/secret_santa_github
cat ~/.ssh/secret_santa_github.pub          # GitHub: repo Settings > Deploy keys > Add (leave "write" OFF)

ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts
ssh-keygen -lf <(ssh-keyscan -t ed25519 github.com 2>/dev/null)   # compare with GitHub's published fingerprints

GIT_SSH_COMMAND="ssh -i $HOME/.ssh/secret_santa_github -o IdentitiesOnly=yes" \
  git clone git@github.com:<owner>/secret-santa.git ~/secret-santa
cd ~/secret-santa
git config core.sshCommand "ssh -i $HOME/.ssh/secret_santa_github -o IdentitiesOnly=yes"
```

(Any other directory works too: set `SANTA_DIR=<dir>` in the `command=` of step 3.)

### 3. The CI key, allowed to do one thing only

On your own machine create a key used for **this project only**:

```bash
ssh-keygen -t ed25519 -N "" -C "secret-santa CI deploy" -f santa_ci_deploy
```

On the server, add the **public** half to `~/.ssh/authorized_keys` as one line. `restrict`
switches off forwarding, agent, X11 and tty; `command=` means the key can run
`server-entry.sh` and nothing else (it accepts only `deploy <40-hex sha>`):

```
restrict,command="/home/<user>/secret-santa/deploy/server-entry.sh" ssh-ed25519 AAAA... secret-santa CI deploy
```

Test it from your machine: `ssh -i santa_ci_deploy <user>@<host> ls` must answer
`refused: this key may only run 'deploy <40-hex commit sha>'`.

### 4. `.env` on the server (never committed, never in Actions)

```bash
cd ~/secret-santa && install -m 600 /dev/null .env && $EDITOR .env
```

```
DATABASE_URL=postgresql://santa:<app password>@<postgres host>:5432/santa
AUTH_ADAPTER=heylark
AUTH_DATABASE_URL=postgresql://santa_auth:<read-only password>@<postgres host>:5432/<auth database>
AUTH_APP_NAME=<app name used in grants>
SESSION_SECRET=<the same value the login service signs with>
LOGIN_URL=https://login.<domain>/
SITE_URL=https://santa.<domain>
ADMIN_TG_IDS=<telegram id>,<telegram id>
NOTIFY_BOT_TOKEN=<bot token of the notifying bot>
# optional, see "Operational alerts" below
TG_LOG_BOT_TOKEN=<token of the ops bot>
TG_LOG_CHAT_ID=<ops group id, e.g. -100...>
TG_LOG_THREAD_SANTA=<topic id for this app, optional>
EVENT_NAME=<shown in the page title>
BUDGET=<text shown to every giver>
# optional: the zone all dates are shown in (IANA name, default Europe/Moscow)
DISPLAY_TIMEZONE=Europe/Moscow
PROFILES_LOCK_AT=<ISO 8601 with timezone, e.g. 2027-12-20T12:00:00+03:00>   # REQUIRED in production
DRAW_AT=<planned draw time, for the countdown>
GIFT_DEADLINE=<ISO 8601 with timezone>
REMINDER_HOURS_BEFORE_LOCK=48
```

Participants must press `/start` in the notifying bot once, or they cannot be messaged
(the admin page lists who was missed).

#### Operational alerts (optional)

Three variables turn on messages to your ops chat for things only the app can see.
It is a **separate ops bot**, not `NOTIFY_BOT_TOKEN` (that one writes to participants).
Without `TG_LOG_BOT_TOKEN` and `TG_LOG_CHAT_ID` the app works exactly the same: alerts
do nothing and one warning is logged at startup. `TG_LOG_THREAD_SANTA` is the topic id
if the chat is a forum; leave it out for a plain chat. The bot must be a member of the chat.

| Event | Text carries |
| --- | --- |
| the app could not start (migrations failed, required variables missing) | stage, exception class, variable *names* |
| `PROFILES_LOCK_AT` not set (production only) | nothing |
| the draw was run | participants, unfilled cards, force yes/no |
| a mailing did not reach everyone | failed and blocked counts |
| the reminder task crashed | task name, exception class |
| progress of the card collection (see below) | counters only |
| 3 server errors (5xx) within 5 minutes | the count and the top 3 `METHOD route-template status ×n` pairs |
| the 5xx stopped (10 quiet minutes) | `🟢 recovered` and the count since the burst began |

Every message follows the ops-group template (`<emoji> <b>🎅 santa</b> · <word>`, a title line, an
italic line; the same look as the other projects). The 5xx alert names ROUTE TEMPLATES
(`PUT /api/admin/profiles/{tg_id}`), never the real path, and it is repeated only when the
picture changes (a different set of top pairs, at most once a minute), not for more of the same.

Alerts never contain names, Telegram ids, addresses, pairs, tokens or exception
messages, only counters, class names and route templates. The same kind is sent at most once per 15
minutes (per process; the app runs a single worker), sending has a 5 s timeout and
runs in the background, and any failure to send is swallowed, so alerts cannot break
a request. A container that restarts in a loop sends one startup alert per restart.

#### Organizer progress messages

Once a minute the app checks how the card collection is going and writes to the same topic. Five
events, each **once**, counters only (no names, ids, addresses or pairs):

| When | Text |
| --- | --- |
| a card became complete (once for every number N) | `Санта: заполнено карточек N из M` (silent) |
| every card is complete (and there are at least 3 people) | `Санта: все M карточек заполнены, можно запускать жеребьёвку` |
| 24 hours before `PROFILES_LOCK_AT`, if cards are missing | `Санта: до закрытия карточек 24 часа, не заполнено K` |
| `PROFILES_LOCK_AT` has come | `Санта: карточки закрыты. Заполнено N из M, не заполнено K` |
| `DRAW_AT` has come (or the lock, if later) and nobody has drawn | `Санта: время жеребьёвки. Заполнено N из M. Запусти её в админке`, plus `не заполнено K, без force жеребьёвка откажет` when cards are missing |

* **Once, across restarts.** Before sending, the app claims a row in `notify_log` (`kind` starts with
  `admin_`, `tg_id` is `0`; the progress kind carries its number, e.g. `admin_progress_3`). A restart
  finds the row and stays quiet. A message that Telegram did not accept is tried again, up to 5 times;
  one whose sending was cut off by a crash is not repeated.
* **Late is better than never.** If the check finds a time event more than 15 minutes past (for
  example a deploy after the lock), it sends it once with the line *с опозданием*.
* **After the draw nothing is sent.** Resetting the draw deletes the `admin_*` rows, so the next
  round starts clean.
* **Off** without `TG_LOG_BOT_TOKEN` and `TG_LOG_CHAT_ID`: nothing is checked and nothing is claimed.
  If the check itself crashes, the usual "background task crashed" alert names the task
  (`admin_tick`) and the exception class.

#### Deploy messages

The same three variables make the server tell the ops chat how each deploy went, from
`deploy/server-entry.sh` itself (nothing is stored in GitHub secrets, the token never leaves the
server's `.env`):

* `✅ 🎅 santa deployed`, the commit subject, `<short sha>`, `healthy` (silent)
* `❌ 🎅 santa deploy failed`, `шаг: <pull|build|recreate|healthcheck> · <short sha>`

Both follow the ops-group template (HTML). One more message comes from CI, because the server
cannot say it: when the *Tests* workflow fails on `main`, the `notify-tests-failed` job in
`deploy.yml` posts `❌ 🎅 santa deploy failed: tests failed, nothing was deployed`
(through `dontkaiad/ops-notify`, pinned by SHA). It needs the GitHub secrets `TG_LOG_BOT_TOKEN` and
`TG_LOG_CHAT_ID`; without them that notice is simply not sent, nothing else depends on them.

`pull` is everything up to the build (git fetch and checkout, a missing `.env`), `build` is the
image build, `recreate` is `up -d --force-recreate`, `healthcheck` is the wait for healthy and the
`/health` probe. A deploy the server refuses on purpose (a commit that is not on `main`, a
request that is not `deploy <sha>`) is not a failed deploy and sends nothing.

* **Where from:** `TG_LOG_BOT_TOKEN`, `TG_LOG_CHAT_ID` and `TG_LOG_THREAD_SANTA` are read from
  `$SANTA_DIR/.env` (default `~/secret-santa/.env`) with `grep '^NAME=' | cut -d= -f2-`. The file
  is never sourced. A value that does not look like a token or a chat id is ignored.
* **To switch it off:** remove or empty `TG_LOG_BOT_TOKEN` (or `TG_LOG_CHAT_ID`) in that `.env`.
  Nothing else changes. The app's own alerts use the same variables, so they go off too; the
  topic alone (`TG_LOG_THREAD_SANTA`) is optional.
* **It cannot hurt a deploy:** `curl --max-time 10`, every error swallowed, and the exit code of
  the deploy is the one the deploy itself had. The token is passed to curl on stdin, so it is in
  no command line, output or Actions log. The text holds only a short sha, a status and a step
  name.
* **The CI key is unchanged:** its forced command still accepts only `deploy <40-hex sha>`.
* **First time:** the deploy that brings this script in is run by the previous version of it, so
  it sends nothing; messages start with the next deploy.

### 5. Reverse proxy

Add to the Caddyfile, then reload Caddy yourself (the deploy never touches it):

```
santa.<domain> {
    reverse_proxy santa:8000
}
```

The proxy reaches the app by container name inside `nexus-arcana_default`; the app
publishes no port on the host.

### 6. GitHub

Repository **Settings > Secrets and variables > Actions**:

| Kind | Name | Value |
|---|---|---|
| Secret | `SERVER_HOST` | server address |
| Secret | `SERVER_USER` | the SSH user from step 3 |
| Secret | `SSH_PRIVATE_KEY` | contents of `santa_ci_deploy` (the **private** file) |
| Secret (optional) | `TG_LOG_BOT_TOKEN`, `TG_LOG_CHAT_ID` | the ops bot and chat, only for the "tests failed, nothing was deployed" notice |
| Secret | `SERVER_HOST_KEY` | the server's host key line, e.g. output of `ssh-keyscan -t ed25519 <host>`; verify its fingerprint against `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run on the server |
| Variable (optional) | `SERVER_PORT` | only if SSH is not on 22 |

The host key is a **secret on purpose**, although it is public information: a repository
*variable* is printed in the Actions log (in the environment header of the step that uses it), a
secret is masked there. The only variable is the optional `SERVER_PORT`.

Then delete the local `santa_ci_deploy` files. The host key is pinned
(`StrictHostKeyChecking=yes`); a changed server key makes the deploy fail instead of trusting it.

### 7. First deploy

Push to `main` and watch the *Tests* then *Deploy* workflows. Or run the same thing by hand on
the server: `cd ~/secret-santa && bash deploy/remote-deploy.sh $(git rev-parse HEAD)`.

## Rolling back

Every deploy keeps two ways back, as images on the server:

* `secret-santa:previous`: the last image that was **healthy** before this deploy;
* `secret-santa:<12-char commit>`: the image built from each deployed commit.

```bash
cd ~/secret-santa
docker images secret-santa                          # what is available

# back to the previous image
docker tag secret-santa:previous secret-santa:local
docker compose -f docker-compose.yml -f docker-compose.heylark.yml up -d --force-recreate --no-deps --no-build santa

# or to a specific commit
docker tag secret-santa:<12-char commit> secret-santa:local   # then the same `up` line
```

Check with `docker inspect santa --format '{{.State.Health.Status}}'`.

Things to know:

* Migrations only move forward. Rolled-back code must work with the current schema; if a
  future migration is not backward compatible, restore the database from a backup instead.
* The deploy entry point refuses a commit older than the deployed one, so the next push to
  `main` deploys the newest code again. To *stay* on the old behaviour, `git revert` the bad
  commit on `main` and push (the clean way to roll forward).
* A failed deploy prints the last 40 log lines of the container and these same commands.

## Quick reference

```bash
docker logs --tail 100 santa
docker compose -f docker-compose.yml -f docker-compose.heylark.yml ps
docker compose -f docker-compose.yml -f docker-compose.heylark.yml up -d --force-recreate santa   # after editing .env
docker exec santa python -m scripts.list_participants                                              # who is in, whose card is ready
```
