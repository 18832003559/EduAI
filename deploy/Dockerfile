FROM node:24-bookworm-slim AS web
WORKDIR /src
COPY package*.json tsconfig.json ./
RUN npm ci
COPY vendor/physicsos ./vendor/physicsos
COPY apps ./apps
COPY packages/physics_adapter ./packages/physics_adapter
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer fonts-noto-cjk pandoc && rm -rf /var/lib/apt/lists/*
COPY validation/requirements.txt validation/requirements.txt
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd -m eduai && mkdir /data && chown eduai /data
COPY services services
COPY migrations migrations
COPY validation/zujuan.py validation/zujuan.py
COPY packages/ai_core packages/ai_core
COPY --from=web /src/apps/web/dist apps/web/dist
ENV EDUAI_DATA=/data PYTHONDONTWRITEBYTECODE=1
USER eduai
CMD ["python","-m","uvicorn","services.api.main:app","--host","0.0.0.0","--port","8765","--no-access-log"]
