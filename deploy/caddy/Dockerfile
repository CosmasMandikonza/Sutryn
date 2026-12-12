FROM caddy:2-builder-alpine@sha256:eb9c50343f779a125fd9d5fc3fbafcde2bafb6d61454af0bdad174f3a4eb6ae6 AS caddy-build
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    XCADDY_SETCAP=0 CGO_ENABLED=0 GOMAXPROCS=2 xcaddy build v2.11.9 --output /tmp/caddy \
    --replace github.com/go-jose/go-jose/v3=github.com/go-jose/go-jose/v3@v3.0.6-0.20261030183946-0e502b87c7aa \
    --replace github.com/klauspost/compress=github.com/klauspost/compress@v1.20.5 \
    --replace golang.org/x/net=golang.org/x/net@v0.65.0 \
    --replace go.opentelemetry.io/otel/sdk/log=go.opentelemetry.io/otel/sdk/log@v1.48.0

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=caddy-build /tmp/caddy /usr/bin/caddy
RUN apk upgrade --no-cache
RUN chown -R 10001:10001 /data /config
COPY Caddyfile /etc/caddy/Caddyfile
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=4s CMD wget -q -O /dev/null http://127.0.0.1:8080/health
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
