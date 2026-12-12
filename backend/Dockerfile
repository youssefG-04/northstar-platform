# syntax=docker/dockerfile:1
# The backend image (ADR-0042): one image for the API, workers, beat, the outbox relay and migrations; the task
# definition chooses the process (docker/entrypoint.sh). Base images are pinned; Renovate bumps them.
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM python:3.13.18-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

FROM python:3.13.18-slim-trixie
# Pango and HarfBuzz for PDFs (ADR-0030); the fonts are bundled in kernel/assets. Tesseract with its Arabic and English
# data reads receipts when no model does (S1.11 part 3; NS_AI_OCR_COMMAND). Debian's security updates are applied at
# every build, and pip is removed: the app never installs anything at run time, and pip's own bundled libraries are
# what the image scan found (ST-SCA-02, S1.13 part 2).
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
    tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip \
 && groupadd --system --gid 10001 northstar \
 && useradd --system --uid 10001 --gid northstar --home-dir /app --shell /usr/sbin/nologin northstar
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=northstar.settings.cell
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY --chown=root:root . .
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 CMD ["/app/docker/healthcheck.sh"]
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["api"]
