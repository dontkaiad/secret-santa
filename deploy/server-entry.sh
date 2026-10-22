#!/usr/bin/env bash
# Entry point for the CI deploy key. On the server this key is pinned in
# ~/.ssh/authorized_keys with command="<path to this file>", so whatever the
# client asks for, THIS script runs and sees the request in SSH_ORIGINAL_COMMAND.
# It accepts exactly one request, "deploy <40-hex commit sha>", and nothing else.
#
# It moves the checkout to that commit (only if it is on origin/main and not older
# than what is deployed), then hands over to deploy/remote-deploy.sh from that
# commit. Never prints secrets and never traces commands.
set -euo pipefail

SANTA_DIR="${SANTA_DIR:-$HOME/secret-santa}"
request="${SSH_ORIGINAL_COMMAND:-}"
pattern='^deploy ([0-9a-f]{40})$'

if ! [[ "$request" =~ $pattern ]]; then
  echo "refused: this key may only run 'deploy <40-hex commit sha>'" >&2
  exit 2
fi
sha="${BASH_REMATCH[1]}"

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
exec bash "$SANTA_DIR/deploy/remote-deploy.sh" "$sha"
