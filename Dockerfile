# Multi-stage Dockerfile for TerraFinOps Intelligence
# Stage 1: Builder
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY pyproject.toml README.md ./
COPY src/ ./src/

# Build wheel
RUN pip install --no-cache-dir build && \
    python -m build --wheel && \
    pip install --no-cache-dir dist/*.whl

# Stage 2: Runtime
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="TerraFinOps Intelligence"
LABEL org.opencontainers.image.description="AI-Powered Terraform Cost Governance Engine"
LABEL org.opencontainers.image.licenses="Apache-2.0"

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin/tfi /usr/local/bin/tfi
COPY --from=builder /usr/local/bin/uvicorn /usr/local/bin/uvicorn

# Create non-root user
RUN useradd --create-home --shell /bin/bash tfi && \
    mkdir -p /home/tfi/.terrafinops && \
    chown -R tfi:tfi /home/tfi

USER tfi
WORKDIR /home/tfi

# Health check for API mode
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# Expose API port
EXPOSE 8080

# Default: show version
CMD ["tfi", "--version"]
