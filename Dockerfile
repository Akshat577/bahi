# One container: build the React app, then run the API, which also serves the built app.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
# The lockfile lists every platform's native build tools, so a clean, exact install works on Linux too.
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist ./static
RUN mkdir -p /app/data && chown -R user /app
USER user
# APP_ENV=production: refuses to start without SECRET_KEY, hides API docs, no demo data unless SEED_DEMO=true.
# WEB_CONCURRENCY: server processes. Keep 1 on SQLite; 2-4 on PostgreSQL.
# FORWARDED_ALLOW_IPS: which proxy's X-Forwarded-* headers to trust (the load balancer's address range).
ENV APP_ENV=production DATABASE_URL=sqlite:////app/data/bahi.db FRONTEND_DIST=/app/static PORT=7860 \
    WEB_CONCURRENCY=1 FORWARDED_ALLOW_IPS=*
EXPOSE 7860
# Seed the demo business on a fresh database (it skips if already there), then serve.
CMD python seed.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} \
    --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS}"
