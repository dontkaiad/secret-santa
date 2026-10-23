#!/usr/bin/env bash
# Rebuild and recreate ONLY the `santa` container, then prove it is healthy.
# Everything else on the host (other containers, the shared network, the database,
# the reverse proxy) is left alone: no restart/stop/rm/prune of anything else.
#
# Needs a .env next to the compose files (created by hand once, see docs/DEPLOY.md);
# `docker compose restart` does not re-read env_file, hence --force-recreate.
# Secrets are never printed, and commands are never traced.
set -euo pipefail

sha="${1:-unknown}"
short="${sha:0:12}"
dir="${SANTA_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
container="${SANTA_CONTAINER:-santa}"
image="${SANTA_IMAGE:-secret-santa:local}"
timeout_s="${SANTA_HEALTH_TIMEOUT:-90}"
poll_s="${SANTA_POLL_SECONDS:-3}"
compose=(docker compose -f docker-compose.yml -f docker-compose.heylark.yml)

fail() {
  echo "DEPLOY FAILED: $*" >&2
  exit 1
}

# Tell server-entry.sh which step we are in (for the message if it fails). Optional.
mark() {
  if [ -n "${SANTA_STEP_FILE:-}" ]; then
    printf '%s' "$1" > "$SANTA_STEP_FILE" 2>/dev/null || true
  fi
}

rollback_help() {
  cat >&2 <<HELP
The previous image is kept. To go back to it:
  docker tag secret-santa:previous ${image}
  cd ${dir} && ${compose[*]} up -d --force-recreate --no-deps --no-build santa
(see docs/DEPLOY.md, "Rolling back")
HELP
}

cd "$dir"
[ -f .env ] || fail "no .env in ${dir}. Create it first (docs/DEPLOY.md); nothing was changed."

# --- before: what is running now? -------------------------------------------------
before="$(docker inspect "$container" --format '{{.State.Health.Status}}' 2>/dev/null || echo none)"
case "$before" in
  healthy)   echo "before: '${container}' is healthy" ;;
  none)      echo "before: '${container}' is not running (first deploy?)" ;;
  *)         echo "before: WARNING '${container}' is ${before}, deploying over it anyway" ;;
esac

# Keep the last KNOWN-GOOD image as the rollback target (only when it is healthy now,
# so two failed deploys in a row cannot overwrite it with a broken image).
if [ "$before" = healthy ] && docker image inspect "$image" >/dev/null 2>&1; then
  docker tag "$image" secret-santa:previous
fi

# --- build and replace santa only ----------------------------------------------------
mark build
echo "building ${short} ..."
"${compose[@]}" build santa
docker tag "$image" "secret-santa:${short}"
mark recreate
echo "recreating '${container}' ..."
"${compose[@]}" up -d --force-recreate --no-deps santa

mark healthcheck
# --- after: wait until healthy -----------------------------------------------------------
start="$(date +%s)"
deadline=$(( start + timeout_s ))
while true; do
  state="$(docker inspect "$container" --format '{{.State.Health.Status}}' 2>/dev/null || echo missing)"
  case "$state" in
    healthy)
      break ;;
    unhealthy)
      echo "--- last log lines of '${container}':" >&2
      docker logs "$container" --tail 40 >&2 || true
      rollback_help
      fail "'${container}' reported unhealthy after deploying ${short}." ;;
    *)
      if [ "$(date +%s)" -ge "$deadline" ]; then
        echo "--- last log lines of '${container}':" >&2
        docker logs "$container" --tail 40 >&2 || true
        rollback_help
        fail "'${container}' did not become healthy within ${timeout_s}s after deploying ${short} (state: ${state})."
      fi
      sleep "$poll_s" ;;
  esac
done

# One explicit probe of /health from inside the container, on top of the container check.
if ! docker exec "$container" python -c \
  "import json,urllib.request as u; assert json.load(u.urlopen('http://127.0.0.1:8000/health', timeout=5))['status']=='ok'" \
  >/dev/null 2>&1; then
  docker logs "$container" --tail 40 >&2 || true
  rollback_help
  fail "'${container}' is healthy per Docker but /health did not answer ok."
fi

echo "DEPLOY OK: ${short} is healthy ($(( $(date +%s) - start ))s after the switch)."
"${compose[@]}" ps santa || true
