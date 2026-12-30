# A mail server that only sends: it receives nothing from outside. See docker/README.md.
FROM ubuntu:24.04
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates opendkim opendkim-tools postfix \
    && rm -rf /var/lib/apt/lists/*
COPY start.sh /usr/local/bin/start
COPY --chmod=755 send-test.sh /usr/local/bin/send-test
# The signing key, and the messages that wait for a server that does not answer.
VOLUME ["/etc/dkimkeys", "/var/spool/postfix"]
CMD ["sh", "/usr/local/bin/start"]
