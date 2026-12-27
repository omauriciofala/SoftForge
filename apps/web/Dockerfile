# syntax=docker/dockerfile:1
# SoftForge Web: imagem multi-stage. Build context = RAIZ do repositório.
#   docker build -f apps/web/Dockerfile --target dev .   -> Vite dev server
#   docker build -f apps/web/Dockerfile .                -> produção (Caddy + estáticos)

# --- deps: dependências npm e código-fonte do frontend ---
FROM node:20-alpine AS deps
WORKDIR /repo/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./

# --- dev: Vite com hot reload ---
FROM deps AS dev
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

# --- build: typecheck + bundle Vite ---
# VITE_API_BASE_URL fica vazio: a API é servida na mesma origem pelo Caddy (/api/*).
FROM deps AS build
RUN npm run build

# --- prod: Caddy servindo os estáticos (Caddyfile montado pelo docker/compose.prod.yml) ---
FROM caddy:2-alpine AS prod
COPY --from=build /repo/apps/web/dist /srv
