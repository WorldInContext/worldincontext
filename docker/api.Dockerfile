# syntax=docker/dockerfile:1
FROM rust:1.94-alpine AS build
WORKDIR /app/rust
COPY rust .
RUN --mount=type=cache,target=/usr/local/cargo/registry --mount=type=cache,target=target \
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

FROM alpine:3.23 AS api
COPY --from=build /usr/local/bin/worldincontext-api /usr/local/bin/
COPY contracts /app/contracts
WORKDIR /app
USER nobody
STOPSIGNAL SIGINT
CMD ["worldincontext-api"]
