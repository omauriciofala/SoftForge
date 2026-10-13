# syntax=docker/dockerfile:1
# SoftForge API: imagem multi-stage.
#   docker build --target dev .   -> hot reload + ferramentas de teste (docker-compose.yml)
#   docker build .                -> produção (stage final "prod")

# --- base: apenas dependências de runtime ---
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN pip install uv

# Instala só as dependências declaradas (o código é copiado depois, preservando o cache).
COPY pyproject.toml ./
RUN uv pip install --system -r pyproject.toml

# --- dev: hot reload, pytest, ruff, mypy ---
FROM base AS dev

RUN uv pip install --system -r pyproject.toml --extra dev
COPY . .

EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# --- prod: sem ferramentas de dev, usuário sem privilégios ---
FROM base AS prod

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/uploads \
    && chown app:app /app/uploads

COPY --chown=app:app . .
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

# --proxy-headers: o IP real do cliente chega via Caddy (X-Forwarded-For).
# A API não é exposta publicamente em produção, só pela rede interna do compose.
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
