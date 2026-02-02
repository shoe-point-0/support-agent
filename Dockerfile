FROM python:3.11-slim

# Install git and ssh for codebase operations
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Install UV
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock README.md ./

# Create venv and install dependencies
RUN uv venv /app/.venv && \
    uv sync --frozen --no-dev

# Copy application code
COPY src/ ./src/
COPY data/ ./data/
COPY evals/ ./evals/

# Set Python path and use the venv
ENV PYTHONPATH=/app/src
ENV PATH="/app/.venv/bin:$PATH"

# Run the agent
CMD ["uv", "run", "-m", "agent.main"]
