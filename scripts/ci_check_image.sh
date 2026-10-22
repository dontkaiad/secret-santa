#!/usr/bin/env bash
# Checks a built image: no secrets or VCS data inside, and it does not run as root.
# Usage: scripts/ci_check_image.sh <image> [decoy-secret-string]
set -euo pipefail
image="${1:?usage: ci_check_image.sh <image> [decoy-secret]}"
decoy="${2:-}"

found="$(docker run --rm --entrypoint sh "$image" -c '
  find / \( -name ".env" -o -name ".env.*" -o -name ".git" -o -name ".claude" \
            -o -name "*.db" -o -name "*.sqlite" -o -name "tests" -o -name ".gitleaks.toml" \) \
       -not -path "/proc/*" -not -path "/sys/*" \
       -not -path "/usr/lib/*" -not -path "/usr/local/lib/python3.12/*" 2>/dev/null || true')"
if [ -n "$found" ]; then
  echo "FAIL: files that must not be in the image:" >&2
  echo "$found" >&2
  exit 1
fi

if [ -n "$decoy" ]; then
  hits="$(docker run --rm --entrypoint sh -e NEEDLE="$decoy" "$image" -c \
    'grep -rIl --exclude-dir=proc --exclude-dir=sys --exclude-dir=dev -F "$NEEDLE" / 2>/dev/null || true')"
  if [ -n "$hits" ]; then
    echo "FAIL: the decoy secret from the build context is inside the image:" >&2
    echo "$hits" >&2
    exit 1
  fi
fi

uid="$(docker run --rm --entrypoint id "$image" -u)"
if [ "$uid" = "0" ]; then
  echo "FAIL: the image runs as root" >&2
  exit 1
fi
configured="$(docker image inspect "$image" --format '{{.Config.User}}')"
[ -n "$configured" ] || { echo "FAIL: the image has no USER set" >&2; exit 1; }

echo "image ok: no .env/.git/.claude/db files, decoy not present, runs as uid ${uid} (user ${configured})"
