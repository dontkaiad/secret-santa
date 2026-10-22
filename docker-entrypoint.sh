#!/bin/sh
# Apply migrations first; if that fails the container exits with the reason
# printed, instead of serving on a broken schema. Then hand over to the command.
set -eu
python -m app.migrate
exec "$@"
