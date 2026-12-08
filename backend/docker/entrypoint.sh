#!/bin/sh
# One image, five processes (ADR-0042). The task definition passes the first argument.
set -eu
process="${1:-api}"
[ "$#" -gt 0 ] && shift
echo "$process" > /tmp/ns-process
case "$process" in
  api)
    # No access log: request paths can carry identifiers (ADR-0012). The load balancer keeps its own logs.
    # No control socket: nothing uses it, and /app is read-only for the process.
    exec gunicorn northstar.wsgi:application --bind 0.0.0.0:8000 --worker-class gthread \
      --workers "${NS_WEB_WORKERS:-3}" --threads "${NS_WEB_THREADS:-4}" --timeout 30 --graceful-timeout 25 \
      --keep-alive 75 --max-requests 2000 --max-requests-jitter 200 --forwarded-allow-ips '*' --no-control-socket \
      "$@" ;;
  worker)
    exec celery -A northstar worker -Q "${NS_WORKER_QUEUES:-default}" --concurrency "${NS_WORKER_CONCURRENCY:-4}" \
      -l info "$@" ;;
  beat)
    # Exactly one beat per cell: the service runs one task, and deployments stop the old task first.
    exec celery -A northstar beat -l info --schedule /tmp/celerybeat-schedule "$@" ;;
  relay)
    exec python manage.py run_outbox_relay "$@" ;;
  migrate)
    # As the owner role (MULTI_TENANCY_DESIGN §3.1), straight to PostgreSQL, not through PgBouncer.
    exec python manage.py migrate --database owner --noinput "$@" ;;
  manage)
    exec python manage.py "$@" ;;
  *)
    echo "unknown process: $process (api, worker, beat, relay, migrate, manage)" >&2
    exit 64 ;;
esac
