# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS development
RUN apt-get update \
    && apt-get install --yes --no-install-recommends gdal-bin git \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# compose.yaml mounts the same folders here, so that the code can change without a new image.
COPY contracts /app/contracts
COPY python /app/python
WORKDIR /app/python/backoffice
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt -c constraints.txt
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# Used by docker/production. The key only serves to build: it is not in the image.
FROM development AS production
RUN SECRET_KEY=build python manage.py collectstatic --noinput \
    && useradd --system backoffice \
    && install --directory --owner backoffice media
USER backoffice
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "120", "wsgi"]
