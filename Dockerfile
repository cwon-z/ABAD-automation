# ABAD 자막2 deck builder: HTTP API that builds the weekly deck on request.
#
#   docker build -t abad-deck-builder .
#   docker build --build-arg WITH_PREVIEW=0 -t abad-deck-builder:slim .   # no LibreOffice (no preview images)
#
FROM python:3.13-slim

# LibreOffice + poppler render every slide into contact sheets for a quick visual check.
# They add about 500 MB; WITH_PREVIEW=0 leaves them out (the deck itself is unaffected).
ARG WITH_PREVIEW=1

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app \
    ABAD_DATA_DIR=/data

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates tzdata fontconfig; \
    if [ "$WITH_PREVIEW" = "1" ]; then \
        apt-get install -y --no-install-recommends libreoffice-impress-nogui poppler-utils fonts-noto-cjk \
        || apt-get install -y --no-install-recommends libreoffice-impress poppler-utils fonts-noto-cjk; \
    fi; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY abad ./abad
RUN set -eux; \
    install -d /usr/local/share/fonts/abad; \
    cp abad/assets/fonts/*.otf /usr/local/share/fonts/abad/; \
    fc-cache -f >/dev/null; \
    useradd --uid 10001 --user-group --home-dir /data --no-create-home --shell /usr/sbin/nologin abad; \
    install -d -o abad -g abad /data; \
    python -m compileall -q abad

USER abad
VOLUME ["/data"]
ENV ABAD_PORT=8000
EXPOSE 8000

# Probes the port in ABAD_PORT, the same variable `serve` listens on: change the port there, not with --port.
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import os, sys, urllib.request as u; o = u.build_opener(u.ProxyHandler({})); url = 'http://127.0.0.1:%s/healthz' % (os.environ.get('ABAD_PORT', '').strip() or '8000'); sys.exit(0 if o.open(url, timeout=8).status == 200 else 1)"]

# `docker run … abad-deck-builder run --date 2026-12-06` builds one deck and exits instead.
ENTRYPOINT ["python", "-m", "abad"]
CMD ["serve", "--host", "0.0.0.0"]
