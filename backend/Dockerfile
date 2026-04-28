FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --upgrade pip && pip install -e ".[dev]"

RUN python -m playwright install --with-deps chromium

COPY src ./src
COPY tests ./tests

EXPOSE 8005
CMD ["uvicorn", "hunt.main:app", "--host", "0.0.0.0", "--port", "8005", "--reload"]
