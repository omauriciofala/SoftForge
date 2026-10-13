# syntax=docker/dockerfile:1
# SoftForge Web: imagem multi-stage. Build context = RAIZ do repositório
# (o codegen Orval precisa do contrato OpenAPI gerado a partir de apps/api).
#   docker build -f apps/web/Dockerfile --target dev .   -> Vite dev server
#   docker build -f apps/web/Dockerfile .                -> produção (Caddy + estáticos)

# --- spec: exporta apps/api/openapi.json a partir do código da API ---
FROM python:3.12-slim AS spec
WORKDIR /repo
RUN pip install --no-cache-dir uv
COPY apps/api/pyproject.toml apps/api/
RUN uv pip install --system -r apps/api/pyproject.toml
COPY apps/api apps/api
COPY tools/scripts/export_openapi.py tools/scripts/
RUN python tools/scripts/export_openapi.py

# --- deps: dependências npm + contrato OpenAPI no caminho esperado pelo orval.config.ts ---
FROM node:20-alpine AS deps
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
COPY --from=spec /repo/apps/api/openapi.json /repo/apps/api/openapi.json

# --- dev: Vite com hot reload ---
FROM deps AS dev
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

# --- build: hooks Orval + typecheck + bundle Vite ---
# VITE_API_BASE_URL fica vazio: a API é servida na mesma origem pelo Caddy (/api/*).
FROM deps AS build
RUN npm run build

# --- prod: Caddy servindo os estáticos (Caddyfile montado pelo docker-compose.prod.yml) ---
FROM caddy:2-alpine AS prod
COPY --from=build /repo/apps/web/dist /srv
