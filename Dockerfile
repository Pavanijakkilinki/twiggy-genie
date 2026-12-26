# ---- Stage 1: Build React + Vite Frontend ----
FROM node:20-alpine AS frontend-builder

WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Same-origin API requests on Railway: leave VITE_API_BASE_URL empty.
ENV VITE_API_BASE_URL=""
RUN npm run build

# ---- Stage 2: Python FastAPI + MCP Runtime ----
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# Install backend Python dependencies
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r ./backend/requirements.txt

# Copy backend source & catalog data (local .env and *.db excluded by .dockerignore)
COPY backend/ ./backend/

# Copy compiled frontend static assets for FastAPI SPA serving
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

# Ensure persistent SQLite mount target exists
RUN mkdir -p /data

WORKDIR /app/backend

EXPOSE 8000

# Idempotently seed restaurants & dishes (preserves existing users/orders/owners),
# then start Uvicorn with a single worker on 0.0.0.0:$PORT (SQLite-safe).
CMD ["sh", "-c", "mkdir -p /data && python scripts/seed_database.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
