#!/bin/sh
# The API answers its health route (which reads the database); other processes are restarted when they exit.
set -eu
[ "$(cat /tmp/ns-process 2>/dev/null || echo api)" = "api" ] || exit 0
exec python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health', timeout=4)"
