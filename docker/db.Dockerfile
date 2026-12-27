# The usual postgis/postgis image only exists for amd64. This one is native on Apple Silicon too.
FROM postgres:17-trixie
RUN apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-17-postgis-3 \
    && rm -rf /var/lib/apt/lists/*
