# syntax=docker/dockerfile:1
# The single-page apps (ADR-0042). APP is "staff" or "portal".
#   docker build --build-arg APP=staff --target dist --output type=local,dest=out/staff .   -> files for S3 + CloudFront
#   docker build --build-arg APP=staff --target serve -t northstar-staff .                -> nginx, for a cell
#                                                                                              without a CDN (eg-1)
FROM node:24.23.0-trixie-slim AS build
ARG APP=staff
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 CI=true
WORKDIR /src
RUN corepack enable
COPY . .
RUN --mount=type=cache,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile \
 && pnpm --filter "@northstar/${APP}" build \
 && mkdir /out && cp -R "apps/${APP}/dist/." /out/

FROM scratch AS dist
COPY --from=build /out/ /

FROM nginxinc/nginx-unprivileged:1.31-alpine3.24 AS serve
# Alpine's security updates are applied at every build (ST-SCA-02, S1.13 part 2); the base image lags behind them.
USER root
RUN apk upgrade --no-cache
COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /out/ /usr/share/nginx/html/
USER 101
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
