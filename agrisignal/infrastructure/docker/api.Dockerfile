# syntax=docker/dockerfile:1
# AgriSignal API + worker runtime (modular monolith: one image serves HTTP and
# runs worker processes). Build context is the repository root:
#   docker build -f infrastructure/docker/api.Dockerfile .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/agrisignal

# Copy only what the Python runtime needs (packages/api_client is TypeScript).
COPY pyproject.toml README.md ./
COPY apps/api ./apps/api
COPY workers ./workers
COPY packages/crop_catalogue ./packages/crop_catalogue
COPY packages/shared_types ./packages/shared_types

RUN pip install --no-cache-dir .

# Run as an unprivileged user (audit M2). The image needs no runtime writes.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
