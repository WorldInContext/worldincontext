# syntax=docker/dockerfile:1
FROM debian:trixie-slim AS build
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl git unzip \
    && rm -rf /var/lib/apt/lists/*
# The same version as .github/workflows/flutter.yml. There is no archive for Linux on ARM.
ARG FLUTTER_VERSION=3.50.4
RUN git clone --quiet --depth 1 --branch "$FLUTTER_VERSION" \
        https://github.com/flutter/flutter /opt/flutter \
    && /opt/flutter/bin/flutter precache --web
ENV PATH=/opt/flutter/bin:$PATH
WORKDIR /app/flutter
COPY flutter .
# The address of the API, as seen by the browser, is written in the application.
ARG API_URL=http://127.0.0.1:8080
RUN --mount=type=cache,target=/root/.pub-cache \
    flutter pub get --enforce-lockfile \
    && cd worldincontext \
    && flutter build web --no-web-resources-cdn --dart-define=API_URL="$API_URL"

FROM nginx:alpine
COPY docker/web.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/flutter/worldincontext/build/web /usr/share/nginx/html
