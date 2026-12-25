FROM python:3.13-slim

# Copy uv directly from the official image (pin to your `uv --version` tag for stricter reproducibility)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install production dependencies first so Docker caches this layer
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Run the app as a non-root user
RUN useradd --create-home --shell /bin/bash appuser

# Copy only runtime files and Alembic migrations
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser main.py config.py database.py models.py schemas.py security.py leaderboard.py ./

USER appuser

EXPOSE 10000

# Apply any pending migrations via DIRECT_URL, then hand PID 1 to uvicorn
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips='*'"]