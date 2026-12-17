FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# libgomp1: needed by onnxruntime (used by the local embedding model).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first so Docker can cache this layer.
# INSTALL_DEV=1 also installs test/lint tools (docker-compose.yml sets it).
ARG INSTALL_DEV=0
COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements.txt \
    && if [ "$INSTALL_DEV" = "1" ]; then pip install -r requirements-dev.txt; fi

COPY . .

EXPOSE 8000

# Default command (production-style). docker-compose.yml overrides it for development.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
