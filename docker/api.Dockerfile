# syntax=docker/dockerfile:1
# Not Alpine: with its C library, requests that come together slow each other down. With 50 of them on
# 18 cores, the API gave fifty times fewer light answers.
FROM rust:1.94-slim-trixie AS build
WORKDIR /app/rust
COPY rust .
RUN --mount=type=cache,target=/usr/local/cargo/registry --mount=type=cache,id=api-trixie,target=target \
    cargo build --release --locked -p worldincontext-api \
    && cp target/release/worldincontext-api /usr/local/bin/

# Gives the API its own database accounts. It needs both psql and the list of columns to read.
FROM postgres:17-trixie AS access
COPY --from=build /usr/local/bin/worldincontext-api /usr/local/bin/
COPY contracts /app/contracts
COPY docker/api-access.sh /usr/local/bin/
WORKDIR /app
USER postgres
ENTRYPOINT []
CMD ["api-access.sh"]

FROM debian:trixie-slim AS api
# The certificates are for the sign-in with other services, and wget for the health check.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates wget \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/worldincontext-api /usr/local/bin/
COPY contracts /app/contracts
WORKDIR /app
USER nobody
STOPSIGNAL SIGINT
CMD ["worldincontext-api"]
