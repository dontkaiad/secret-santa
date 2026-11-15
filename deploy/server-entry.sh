#!/usr/bin/env bash
# Entry point for the CI deploy key. On the server this key is pinned in
# ~/.ssh/authorized_keys with command="<path to this file>", so whatever the
# client asks for, THIS script runs and sees the request in SSH_ORIGINAL_COMMAND.
# It accepts exactly one request, "deploy <40-hex commit sha>", and nothing else.
#
# It moves the checkout to that commit (only if it is on origin/main and not older
# than what is deployed), then runs deploy/remote-deploy.sh from that commit and
# tells the ops chat how it went (see "Deploy messages" in docs/DEPLOY.md).
# Never prints secrets and never traces commands.
set -euo pipefail

SANTA_DIR="${SANTA_DIR:-$HOME/secret-santa}"
request="${SSH_ORIGINAL_COMMAND:-}"
pattern='^deploy ([0-9a-f]{40})$'

if ! [[ "$request" =~ $pattern ]]; then
  echo "refused: this key may only run 'deploy <40-hex commit sha>'" >&2
  exit 2
fi
sha="${BASH_REMATCH[1]}"
short="${sha:0:7}"

# --- the message to the ops chat ----------------------------------------------------
# TG_LOG_* are read from the project's own .env with grep, never sourced (a .env is
# data, not code). Missing or malformed values: silently no message. The token goes to
# curl on stdin as a config line, so it is in no argument list, no output and no log.
# Sending can neither change the exit code of a deploy nor hold it up (10 s at most).
read_env() {
  local name="$1" file="$SANTA_DIR/.env" value
  [ -r "$file" ] || return 0
  value="$(grep "^${name}=" "$file" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)"
  value="${value#\"}"; value="${value%\"}"; value="${value#\'}"; value="${value%\'}"
  printf '%s' "$value"
}

# The texts follow the ops-group template (the same as ops/ops-notify.sh in heylark-infra):
# "<emoji> <b>🎅 santa</b> <word>", a line of detail, parse_mode HTML. A good deploy is silent.
esc() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

notify() {
  local text="$1" silent="${2:-}" token chat thread
  token="$(read_env TG_LOG_BOT_TOKEN)"
  chat="$(read_env TG_LOG_CHAT_ID)"
  thread="$(read_env TG_LOG_THREAD_SANTA)"
  if ! [[ "$token" =~ ^[0-9]+:[A-Za-z0-9_-]+$ && "$chat" =~ ^-?[0-9]+$ ]]; then
    return 0
  fi
  local args=(-d "chat_id=${chat}" -d "parse_mode=HTML" -d "disable_web_page_preview=true"
              --data-urlencode "text=${text}")
  [ -n "$silent" ] && args+=(-d "disable_notification=true")
  if [[ "$thread" =~ ^[0-9]+$ ]]; then
    args+=(-d "message_thread_id=${thread}")
  fi
  printf 'url = "https://api.telegram.org/bot%s/sendMessage"\n' "$token" |
    curl -s --connect-timeout 5 --max-time 10 --config - "${args[@]}" >/dev/null 2>&1 || true
  return 0
}

# remote-deploy.sh writes the step it is in (build, recreate, healthcheck) into this file.
stepfile="$(mktemp)"
printf 'pull' > "$stepfile"
trap 'rm -f "$stepfile"' EXIT

on_failure() {
  local rc=$?
  trap - ERR
  local step
  step="$(cat "$stepfile" 2>/dev/null || true)"
  case "$step" in pull | build | recreate | healthcheck) ;; *) step=pull ;; esac
  notify "❌ <b>🎅 santa</b> deploy failed"$'\n'"шаг: ${step} · <code>${short}</code>" || true
  exit "$rc"
}
trap on_failure ERR       # only a failing step; the refusals below exit on purpose and say nothing

cd "$SANTA_DIR"
git fetch --quiet --prune origin main

if ! git cat-file -e "${sha}^{commit}" 2>/dev/null; then
  echo "refused: commit ${sha:0:12} is not known on origin/main" >&2
  exit 1
fi
if ! git merge-base --is-ancestor "$sha" origin/main; then
  echo "refused: commit ${sha:0:12} is not part of origin/main" >&2
  exit 1
fi
current="$(git rev-parse HEAD 2>/dev/null || true)"
if [ -n "$current" ] && [ "$current" != "$sha" ] && git merge-base --is-ancestor "$sha" "$current"; then
  echo "refused: ${sha:0:12} is older than the deployed ${current:0:12}; to roll back see docs/DEPLOY.md" >&2
  exit 1
fi

git checkout --quiet --detach "$sha"
echo "checked out ${sha:0:12}"
SANTA_STEP_FILE="$stepfile" bash "$SANTA_DIR/deploy/remote-deploy.sh" "$sha"
subject="$(git log -1 --format=%s "$sha" 2>/dev/null | head -c 300 || true)"
msg="✅ <b>🎅 santa</b> deployed"
[ -n "$subject" ] && msg+=$'\n'"$(esc "$subject")"
msg+=$'\n'"<code>${short}</code>"$'\n'"healthy"
notify "$msg" silent || true
