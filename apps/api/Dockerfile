# syntax=docker/dockerfile:1
# SoftForge API: imagem multi-stage. Build context = RAIZ do repositório.
#   docker build -f apps/api/Dockerfile --target dev .       -> hot reload + testes
#   docker build -f apps/api/Dockerfile --target prod .      -> API standalone (sem SPA)
#   docker build -f apps/api/Dockerfile --target prod-spa .  -> API + bundle SPA embarcado (agy1)

# --- base: apenas dependências de runtime ---
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN pip install uv

# Instala só as dependências declaradas (o código é copiado depois, preservando o cache).
COPY apps/api/pyproject.toml ./
RUN uv pip install --system -r pyproject.toml

# --- dev: hot reload, pytest, ruff, mypy ---
FROM base AS dev

RUN uv pip install --system -r pyproject.toml --extra dev
COPY apps/api/ ./

EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--proxy-headers", "--forwarded-allow-ips", "*"]

# --- web-build: compila a SPA React/Vite ---
FROM node:20-alpine AS web-build

WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

# --- prod: sem ferramentas de dev, usuário sem privilégios (standalone com Caddy) ---
FROM base AS prod

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/uploads \
    && chown app:app /app/uploads

COPY --chown=app:app apps/api/ ./
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

# --proxy-headers: o IP real do cliente chega via Traefik/Caddy (X-Forwarded-For).
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

# --- prod-spa: API servindo o bundle estático da SPA (sem Caddy no agy1) ---
FROM prod AS prod-spa

COPY --from=web-build --chown=app:app /repo/apps/web/dist /app/web_dist
