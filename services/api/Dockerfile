# services/api/Dockerfile
# Production-ready FastAPI container with hot-reload in dev mode.
#
# Build context: repo root  (docker compose sets context: ..)
# CMD uses --reload so source-code volume mounts take effect immediately.

FROM python:3.12-slim

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        wget curl build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first (layer-cached unless requirements change)
COPY services/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy full application source
COPY services/ /app/services/
COPY data/     /app/data/

# Create non-root user for security
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser
USER appuser

EXPOSE 8000

# --reload enables hot-reload when source is volume-mounted
CMD ["uvicorn", "services.api.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--reload", \
     "--reload-dir", "/app/services", \
     "--log-level", "info"]
