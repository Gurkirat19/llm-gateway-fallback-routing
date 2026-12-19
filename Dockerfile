# Stage 1: build the React frontend (Muse Ant Design Dashboard template,
# adapted — see frontend/ATTRIBUTION.md)
FROM node:22-alpine AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI gateway serving API + built frontend
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GATEWAY_DB_PATH=/data/gateway.db

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY --from=frontend-build /build/dist ./frontend/dist

RUN mkdir -p /data && useradd --create-home gateway && chown -R gateway /data /app
USER gateway
VOLUME ["/data"]
EXPOSE 8000
# Render (and most PaaS) inject $PORT; default to 8000 for local Docker.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT:-8000}/health')"
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-server-header
