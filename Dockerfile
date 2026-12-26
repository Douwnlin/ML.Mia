# Mia FastAPI — use with Railway, Fly.io, Render, Google Cloud Run, etc.
# Set env MIA_API_ONLY=1 on the host for a lean public decision API (recommended for Replit integration).

FROM python:3.11-slim-bookworm

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV OMP_NUM_THREADS=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# Cloud platforms inject PORT; default 8000 for local docker run -p 8000:8000
CMD ["/bin/sh", "-c", "exec python -m uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
