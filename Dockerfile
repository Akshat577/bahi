# One container: build the React app, then run the API, which also serves the built app.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
# install (not ci) so Linux builds of native tools get fetched even though the lockfile was made on macOS
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt ./
# httpx: the demo seeder drives the API through FastAPI's TestClient
RUN pip install -r requirements.txt httpx==0.28.1
COPY backend/ ./
COPY --from=web /web/dist ./static
RUN mkdir -p /app/data && chown -R user /app
USER user
ENV DATABASE_URL=sqlite:////app/data/bahi.db FRONTEND_DIST=/app/static PORT=7860
EXPOSE 7860
# Seed the demo business on a fresh database (it skips if already there), then serve.
CMD python seed.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips="*"
