# syntax=docker/dockerfile:1
# Development only: the settings of python/backoffice have a public key and a default account.
FROM python:3.13-slim-trixie
RUN apt-get update \
    && apt-get install --yes --no-install-recommends gdal-bin \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# compose.yaml mounts the same folders here, so that the code can change without a new image.
COPY contracts /app/contracts
COPY python /app/python
WORKDIR /app/python/backoffice
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt -c constraints.txt
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
