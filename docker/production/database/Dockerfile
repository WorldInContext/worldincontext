# The tools that create, back up and restore the database. pg_dump has the version of the server.
FROM restic/restic:0.18.1 AS restic

FROM postgres:17-trixie
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=restic /usr/bin/restic /usr/local/bin/
COPY database.sh /usr/local/bin/
ENTRYPOINT ["database.sh"]
