FROM python:3.12-alpine@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DATABASE_URL=sqlite:////data/sutryn.db MEDIA_LOCAL_DIR=/data/media
RUN apk upgrade --no-cache && apk add --no-cache ffmpeg libmagic \
    && addgroup -g 10001 sutryn && adduser -D -u 10001 -G sutryn sutryn \
    && mkdir /data && chown sutryn:sutryn /data && chmod 0750 /data
WORKDIR /app
COPY pyproject.toml constraints.txt ./
COPY app ./app
RUN pip install --no-cache-dir -c constraints.txt '.[ai]'
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=15s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "60"]
