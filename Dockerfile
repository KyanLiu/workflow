# syntax=docker/dockerfile:1

FROM python:3.11-slim AS base

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd --create-home --shell /bin/bash app

# Install Python dependencies
FROM base AS deps

COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[all]"

# Final image
FROM base AS runtime

# Copy installed packages from deps stage
COPY --from=deps /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=deps /usr/local/bin /usr/local/bin

# Copy application code
COPY --chown=app:app . .

# Install the package
RUN pip install --no-cache-dir -e .

USER app

# Default environment
ENV WF_DB_HOST=postgres \
    WF_DB_PORT=5432 \
    WF_DB_USER=workflow \
    WF_DB_PASSWORD=workflow \
    WF_DB_NAME=workflow \
    WF_LOG_LEVEL=INFO \
    WF_LOG_FORMAT=json

EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/_/health', timeout=5).raise_for_status()"

CMD ["uvicorn", "workflow.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
