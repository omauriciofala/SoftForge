"""Conector HTTP assíncrono para a API v2 do Conta Azul (`api-v2.contaazul.com`)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import httpx

from src.config import settings
from src.core.errors import AppException
from src.slices.toolbox.oauth_conta_azul import refresh_conta_azul_access_token

TokenRefreshCallback = Callable[[dict[str, Any]], Awaitable[None]]


def _extract_paginated(payload: Any) -> tuple[list[dict[str, Any]], int]:
    """Normaliza respostas paginadas ou listas diretas retornadas pela API v2 do Conta Azul."""
    if isinstance(payload, list):
        items = [x for x in payload if isinstance(x, dict)]
        return items, len(items)
    if not isinstance(payload, dict):
        return [], 0

    raw_items: list[Any] = []
    for key in ("itens", "items", "data", "conteudo"):
        candidate = payload.get(key)
        if isinstance(candidate, list):
            raw_items = candidate
            break
    items = [x for x in raw_items if isinstance(x, dict)]

    total_raw = (
        payload.get("itens_totais")
        if payload.get("itens_totais") is not None
        else payload.get("totalItems")
        if payload.get("totalItems") is not None
        else payload.get("total")
        if payload.get("total") is not None
        else payload.get("total_itens")
    )
    total = int(total_raw) if total_raw is not None else len(items)
    return items, total


class ContaAzulClient:
    """Cliente REST assíncrono com auto-refresh OAuth 2.0 e backoff exponencial para HTTP 429."""

    def __init__(
        self,
        *,
        access_token: str,
        refresh_token: str,
        expires_at: int,
        client_id: str,
        client_secret: str,
        base_url: str | None = None,
        on_tokens_refreshed: TokenRefreshCallback | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 4,
        base_backoff: float = 0.5,
        max_backoff: float = 10.0,
    ) -> None:
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_at = int(expires_at or 0)
        self.client_id = client_id
        self.client_secret = client_secret
        self.base_url = (base_url or settings.CONTA_AZUL_API_BASE_URL).rstrip("/")
        self.on_tokens_refreshed = on_tokens_refreshed
        self.transport = transport
        self.max_retries = max(1, int(max_retries))
        self.base_backoff = max(0.0, float(base_backoff))
        self.max_backoff = max(0.0, float(max_backoff))

    async def _refresh_tokens(self) -> None:
        bundle = await refresh_conta_azul_access_token(
            refresh_token=self.refresh_token,
            client_id=self.client_id,
            client_secret=self.client_secret,
            transport=self.transport,
        )
        self.access_token = bundle["access_token"]
        self.refresh_token = bundle["refresh_token"]
        self.expires_at = int(time.time()) + int(bundle.get("expires_in") or 3600)
        if self.on_tokens_refreshed is not None:
            await self.on_tokens_refreshed(
                {
                    "access_token": self.access_token,
                    "refresh_token": self.refresh_token,
                    "expires_at": self.expires_at,
                    "token_type": bundle.get("token_type") or "Bearer",
                }
            )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        if self.expires_at and self.expires_at <= int(time.time()) + 120 and self.refresh_token:
            await self._refresh_tokens()

        url = f"{self.base_url}{path}"
        refreshed_after_401 = False

        async with httpx.AsyncClient(timeout=25.0, transport=self.transport) as client:
            for attempt in range(self.max_retries + 1):
                resp = await client.request(
                    method,
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {self.access_token}",
                        "Accept": "application/json",
                    },
                )

                if resp.status_code == 401 and not refreshed_after_401 and self.refresh_token:
                    refreshed_after_401 = True
                    await self._refresh_tokens()
                    continue

                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < self.max_retries:
                        retry_after_raw = resp.headers.get("Retry-After")
                        delay = self.base_backoff * (2**attempt)
                        if retry_after_raw:
                            try:
                                delay = float(retry_after_raw)
                            except ValueError:
                                pass
                        delay = min(delay, self.max_backoff)
                        if delay > 0:
                            await asyncio.sleep(delay)
                        continue

                if resp.status_code == 404:
                    raise AppException(
                        message=f"Recurso não encontrado no Conta Azul ({path}).",
                        status_code=404,
                        code="CONTA_AZUL_NOT_FOUND",
                    )

                if resp.status_code >= 400:
                    detail = resp.text[:300]
                    raise AppException(
                        message=f"Erro na API do Conta Azul ({resp.status_code}): {detail}",
                        status_code=502 if resp.status_code >= 500 else 400,
                        code="CONTA_AZUL_API_ERROR",
                    )

                if not resp.content:
                    return {}
                return resp.json()

        raise AppException(
            message="Limite de tentativas excedido ao comunicar com o Conta Azul.",
            status_code=502,
            code="CONTA_AZUL_RETRY_EXHAUSTED",
        )

    async def _request_with_fallback(
        self,
        paths: list[str],
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        last_exc: AppException | None = None
        for path in paths:
            try:
                return await self._request("GET", path, params=params)
            except AppException as exc:
                if exc.status_code == 404:
                    last_exc = exc
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return {}

    async def list_pessoas(self, *, page: int = 1, page_size: int = 50) -> tuple[list[dict[str, Any]], int]:
        data = await self._request(
            "GET",
            "/v1/pessoas",
            params={"pagina": page, "tamanho_pagina": page_size},
        )
        return _extract_paginated(data)

    async def list_contas_financeiras(
        self, *, page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, Any]], int]:
        data = await self._request(
            "GET",
            "/v1/conta-financeira",
            params={"pagina": page, "tamanho_pagina": page_size},
        )
        return _extract_paginated(data)

    async def get_conta_saldo_atual(self, account_id: str) -> float:
        data = await self._request("GET", f"/v1/conta-financeira/{account_id}/saldo-atual")
        if isinstance(data, dict):
            for key in ("saldo_atual", "saldoAtual", "saldo", "valor", "balance"):
                if data.get(key) is not None:
                    return round(float(data[key]), 2)
        if isinstance(data, (int, float)):
            return round(float(data), 2)
        return 0.0

    async def list_categorias(
        self, *, page: int = 1, page_size: int = 100
    ) -> tuple[list[dict[str, Any]], int]:
        data = await self._request_with_fallback(
            ["/v1/categorias", "/v1/financeiro/categorias"],
            params={"pagina": page, "tamanho_pagina": page_size},
        )
        return _extract_paginated(data)

    async def list_centros_de_custo(
        self, *, page: int = 1, page_size: int = 100
    ) -> tuple[list[dict[str, Any]], int]:
        data = await self._request_with_fallback(
            ["/v1/centro-de-custo", "/v1/financeiro/centros-de-custo"],
            params={"pagina": page, "tamanho_pagina": page_size},
        )
        return _extract_paginated(data)

    async def list_contas_a_pagar(
        self,
        *,
        date_from: str,
        date_to: str,
        status_filter: str = "all",
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        params: dict[str, Any] = {
            "pagina": page,
            "tamanho_pagina": page_size,
            "data_vencimento_de": date_from,
            "data_vencimento_ate": date_to,
        }
        if status_filter == "open":
            params["status"] = "EM_ABERTO"
        elif status_filter == "paid":
            params["status"] = "QUITADO"
        data = await self._request(
            "GET",
            "/v1/financeiro/eventos-financeiros/contas-a-pagar/buscar",
            params=params,
        )
        return _extract_paginated(data)

    async def list_contas_a_receber(
        self,
        *,
        date_from: str,
        date_to: str,
        status_filter: str = "all",
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        params: dict[str, Any] = {
            "pagina": page,
            "tamanho_pagina": page_size,
            "data_vencimento_de": date_from,
            "data_vencimento_ate": date_to,
        }
        if status_filter == "open":
            params["status"] = "EM_ABERTO"
        elif status_filter == "paid":
            params["status"] = "QUITADO"
        data = await self._request(
            "GET",
            "/v1/financeiro/eventos-financeiros/contas-a-receber/buscar",
            params=params,
        )
        return _extract_paginated(data)

    async def get_parcela_detail(self, parcela_id: str) -> dict[str, Any]:
        data = await self._request(
            "GET",
            f"/v1/financeiro/eventos-financeiros/parcelas/{parcela_id}",
        )
        return data if isinstance(data, dict) else {}

    async def test_connection(self) -> dict[str, Any]:
        accounts, total = await self.list_contas_financeiras(page=1, page_size=5)
        company_name = None
        if accounts:
            first = accounts[0]
            company_name = first.get("empresa") or first.get("nome_empresa")
        return {
            "ok": True,
            "accounts_count": total,
            "company_name": company_name,
        }

    async def preview_counts(self, options: dict[str, Any]) -> dict[str, int]:
        counts: dict[str, int] = {}
        date_from, date_to = resolve_conta_azul_date_bounds(options)
        status_filter = str(options.get("status_filter") or "all")

        if options.get("import_pessoas", True):
            _, total = await self.list_pessoas(page=1, page_size=1)
            counts["pessoas"] = total
        if options.get("import_accounts", True):
            _, total = await self.list_contas_financeiras(page=1, page_size=1)
            counts["accounts"] = total
        if options.get("import_categories", True):
            _, total = await self.list_categorias(page=1, page_size=1)
            counts["categories"] = total
        if options.get("import_cost_centers", True):
            _, total = await self.list_centros_de_custo(page=1, page_size=1)
            counts["cost_centers"] = total
        if options.get("import_payables", True):
            _, total = await self.list_contas_a_pagar(
                date_from=date_from,
                date_to=date_to,
                status_filter=status_filter,
                page=1,
                page_size=1,
            )
            counts["payables"] = total
        if options.get("import_receivables", True):
            _, total = await self.list_contas_a_receber(
                date_from=date_from,
                date_to=date_to,
                status_filter=status_filter,
                page=1,
                page_size=1,
            )
            counts["receivables"] = total
        return counts


def resolve_conta_azul_date_bounds(options: dict[str, Any]) -> tuple[str, str]:
    """Resolve janela `data_vencimento_de` e `data_vencimento_ate` a partir das opções do Wizard."""
    today = date.today()
    mode = str(options.get("period_mode") or "last_year")
    if mode == "custom":
        df = str(options.get("date_from") or "").strip()[:10]
        dt = str(options.get("date_to") or "").strip()[:10]
        if df and dt:
            return df, dt
    if mode == "all":
        return "2000-01-01", (today + timedelta(days=3650)).isoformat()
    # Padrão: último ano até 1 ano à frente (abrange títulos recentes e a vencer)
    return (today - timedelta(days=365)).isoformat(), (today + timedelta(days=365)).isoformat()
