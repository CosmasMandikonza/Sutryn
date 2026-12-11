FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache
RUN chown -R 10001:10001 /data /config
COPY Caddyfile /etc/caddy/Caddyfile
USER 10001:10001
HEALTHCHECK --interval=10s --timeout=4s CMD wget -q -O /dev/null http://127.0.0.1:8080/health
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
