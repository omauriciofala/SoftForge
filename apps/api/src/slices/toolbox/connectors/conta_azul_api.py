"""Conector HTTP assíncrono para a API v2 do Conta Azul (`api-v2.contaazul.com`)."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from src.config import settings
from src.core.errors import AppException
from src.slices.toolbox.oauth_conta_azul import refresh_conta_azul_access_token

TokenRefreshCallback = Callable[[dict[str, Any]], Awaitable[None]]
TokenRefreshFailedCallback = Callable[[str], Awaitable[None]]

CONTA_AZUL_ALLOWED_PAGE_SIZES: tuple[int, ...] = (10, 20, 50, 100, 200, 500, 1000)
CONTA_AZUL_MAX_DATE_SPAN_DAYS: int = 364


def normalize_conta_azul_page_size(page_size: int) -> int:
    """Normaliza `tamanho_pagina` para um dos valores aceitos pela API v2 do Conta Azul."""
    requested = int(page_size)
    for allowed in CONTA_AZUL_ALLOWED_PAGE_SIZES:
        if requested <= allowed:
            return allowed
    return CONTA_AZUL_ALLOWED_PAGE_SIZES[-1]


def split_conta_azul_date_windows(
    date_from: str,
    date_to: str,
    max_span_days: int = CONTA_AZUL_MAX_DATE_SPAN_DAYS,
) -> list[tuple[str, str]]:
    """Fatia intervalos de vencimento em janelas contíguas de no máximo 365 dias inclusivos."""
    start = date.fromisoformat(str(date_from).strip()[:10])
    end = date.fromisoformat(str(date_to).strip()[:10])
    if end < start:
        start, end = end, start
    span = max(0, int(max_span_days))
    windows: list[tuple[str, str]] = []
    cur = start
    while cur <= end:
        win_end = min(end, cur + timedelta(days=span))
        windows.append((cur.isoformat(), win_end.isoformat()))
        cur = win_end + timedelta(days=1)
    return windows


def normalize_conta_azul_date(raw: Any) -> str | None:
    """Normaliza datas da API Conta Azul (`DD/MM/YYYY`, `YYYY-MM-DD` ou ISO timestamp) para `YYYY-MM-DD`."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    br_match = re.match(r"^(\d{2})/(\d{2})/(\d{4})", text)
    if br_match:
        day, month, year = br_match.groups()
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            return None
    iso_match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if iso_match:
        year, month, day = iso_match.groups()
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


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
        on_refresh_failed: TokenRefreshFailedCallback | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 4,
        base_backoff: float = 0.5,
        max_backoff: float = 10.0,
        min_request_interval: float | None = None,
    ) -> None:
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.expires_at = int(expires_at or 0)
        self.client_id = client_id
        self.client_secret = client_secret
        self.base_url = (base_url or settings.CONTA_AZUL_API_BASE_URL).rstrip("/")
        self.on_tokens_refreshed = on_tokens_refreshed
        self.on_refresh_failed = on_refresh_failed
        self.transport = transport
        self.max_retries = max(1, int(max_retries))
        self.base_backoff = max(0.0, float(base_backoff))
        self.max_backoff = max(0.0, float(max_backoff))
        if min_request_interval is None:
            self.min_request_interval = 0.0 if transport is not None else 0.08
        else:
            self.min_request_interval = max(0.0, float(min_request_interval))
        self._last_request_ts: float = 0.0
        self._http_client: httpx.AsyncClient | None = None

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=25.0,
                transport=self.transport,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

    async def __aenter__(self) -> ContaAzulClient:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def ensure_fresh_token(self) -> None:
        if self.expires_at and self.expires_at <= int(time.time()) + 120 and self.refresh_token:
            await self._refresh_tokens()

    async def _refresh_tokens(self) -> None:
        try:
            bundle = await refresh_conta_azul_access_token(
                refresh_token=self.refresh_token,
                client_id=self.client_id,
                client_secret=self.client_secret,
                transport=self.transport,
            )
        except AppException as exc:
            if self.on_refresh_failed is not None:
                await self.on_refresh_failed(exc.message)
            raise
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
        await self.ensure_fresh_token()

        url = f"{self.base_url}{path}"
        refreshed_after_401 = False
        client = self._get_http_client()

        for attempt in range(self.max_retries + 1):
            if self.min_request_interval > 0:
                elapsed = time.monotonic() - self._last_request_ts
                if elapsed < self.min_request_interval:
                    await asyncio.sleep(self.min_request_interval - elapsed)
                self._last_request_ts = time.monotonic()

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
            params={"pagina": page, "tamanho_pagina": normalize_conta_azul_page_size(page_size)},
        )
        return _extract_paginated(data)

    async def list_contas_financeiras(
        self, *, page: int = 1, page_size: int = 50
    ) -> tuple[list[dict[str, Any]], int]:
        data = await self._request(
            "GET",
            "/v1/conta-financeira",
            params={"pagina": page, "tamanho_pagina": normalize_conta_azul_page_size(page_size)},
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
            params={"pagina": page, "tamanho_pagina": normalize_conta_azul_page_size(page_size)},
        )
        return _extract_paginated(data)

    async def list_centros_de_custo(
        self, *, page: int = 1, page_size: int = 100
    ) -> tuple[list[dict[str, Any]], int]:
        data = await self._request_with_fallback(
            ["/v1/centro-de-custo", "/v1/financeiro/centros-de-custo"],
            params={"pagina": page, "tamanho_pagina": normalize_conta_azul_page_size(page_size)},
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
            "tamanho_pagina": normalize_conta_azul_page_size(page_size),
            "data_vencimento_de": date_from,
            "data_vencimento_ate": date_to,
        }
        if status_filter == "open":
            params["status"] = ["EM_ABERTO", "ATRASADO", "RECEBIDO_PARCIAL"]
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
            "tamanho_pagina": normalize_conta_azul_page_size(page_size),
            "data_vencimento_de": date_from,
            "data_vencimento_ate": date_to,
        }
        if status_filter == "open":
            params["status"] = ["EM_ABERTO", "ATRASADO", "RECEBIDO_PARCIAL"]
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

    async def list_parcela_baixas(self, parcela_id: str) -> list[dict[str, Any]]:
        """Consulta baixas de uma parcela via endpoint dedicado da API v2."""
        try:
            data = await self._request(
                "GET",
                f"/v1/financeiro/eventos-financeiros/parcelas/{parcela_id}/baixa",
            )
        except AppException as exc:
            if exc.status_code == 404:
                return []
            raise
        items, _ = _extract_paginated(data)
        return items

    async def list_transferencias(
        self,
        *,
        date_from: str,
        date_to: str,
        page: int = 1,
        page_size: int = 100,
    ) -> tuple[list[dict[str, Any]], int]:
        """Lista transferências efetivadas entre contas financeiras na API v2 do Conta Azul."""
        try:
            data = await self._request(
                "GET",
                "/v1/financeiro/transferencias",
                params={
                    "pagina": page,
                    "tamanho_pagina": normalize_conta_azul_page_size(page_size),
                    "data_inicio": date_from,
                    "data_fim": date_to,
                },
            )
        except AppException as exc:
            if exc.status_code == 404:
                return [], 0
            raise
        return _extract_paginated(data)

    async def test_connection(self) -> dict[str, Any]:
        accounts, total = await self.list_contas_financeiras(page=1, page_size=10)
        company_name = None
        if accounts:
            first = accounts[0]
            company_name = first.get("empresa") or first.get("nome_empresa")
        return {
            "ok": True,
            "accounts_count": total,
            "company_name": company_name,
        }

    async def _preview_parcelas_across_windows(
        self,
        fetcher: Callable[..., Awaitable[tuple[list[dict[str, Any]], int]]],
        *,
        date_from: str,
        date_to: str,
        status_filter: str,
        limit: int,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Soma totais e coleta amostras respeitando janelas de até 365 dias da API v2."""
        windows = split_conta_azul_date_windows(date_from, date_to)
        fetch_size = normalize_conta_azul_page_size(limit)
        total_sum = 0
        collected: list[dict[str, Any]] = []
        for w_from, w_to in windows:
            items, w_total = await fetcher(
                date_from=w_from,
                date_to=w_to,
                status_filter=status_filter,
                page=1,
                page_size=fetch_size,
            )
            total_sum += int(w_total or 0)
            if len(collected) < limit and items:
                needed = limit - len(collected)
                collected.extend(_sanitize_parcela_sample(it) for it in items[:needed])
        return total_sum, collected

    async def _preview_transferencias_across_windows(
        self,
        *,
        date_from: str,
        date_to: str,
        limit: int,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Soma totais e coleta amostras de transferências respeitando janelas de até 365 dias."""
        windows = split_conta_azul_date_windows(date_from, date_to)
        fetch_size = normalize_conta_azul_page_size(limit)
        total_sum = 0
        collected: list[dict[str, Any]] = []
        for w_from, w_to in windows:
            items, w_total = await self.list_transferencias(
                date_from=w_from,
                date_to=w_to,
                page=1,
                page_size=fetch_size,
            )
            total_sum += int(w_total or 0)
            if len(collected) < limit and items:
                needed = limit - len(collected)
                collected.extend(_sanitize_transfer_sample(it) for it in items[:needed])
        return total_sum, collected

    async def preview_summary(
        self,
        options: dict[str, Any],
        *,
        sample_limit: int = 5,
    ) -> tuple[dict[str, int], dict[str, list[dict[str, Any]]]]:
        counts: dict[str, int] = {}
        samples: dict[str, list[dict[str, Any]]] = {}
        date_from, date_to = resolve_conta_azul_date_bounds(options)
        status_filter = str(options.get("status_filter") or "all")
        limit = max(1, min(10, int(sample_limit)))
        fetch_size = normalize_conta_azul_page_size(limit)

        if options.get("import_pessoas", True):
            items, total = await self.list_pessoas(page=1, page_size=fetch_size)
            counts["pessoas"] = total
            samples["pessoas"] = [
                {
                    "id": str(it.get("id") or ""),
                    "name": str(it.get("nome") or it.get("razao_social") or "").strip(),
                    "document": str(it.get("cnpj") or it.get("cpf") or it.get("documento") or "").strip() or None,
                    "email": str(it.get("email") or it.get("email_principal") or "").strip() or None,
                }
                for it in items[:limit]
            ]
        if options.get("import_accounts", True):
            items, total = await self.list_contas_financeiras(page=1, page_size=fetch_size)
            counts["accounts"] = total
            samples["accounts"] = [
                {
                    "id": str(it.get("id") or ""),
                    "name": str(it.get("nome") or it.get("descricao") or "").strip(),
                    "account_type": str(it.get("tipo") or it.get("tipo_conta") or "").strip() or "CONTA_CORRENTE",
                    "active": bool(it.get("ativo", True)),
                }
                for it in items[:limit]
            ]
        if options.get("import_categories", True):
            items, total = await self.list_categorias(page=1, page_size=fetch_size)
            counts["categories"] = total
            samples["categories"] = [
                {
                    "id": str(it.get("id") or ""),
                    "name": str(it.get("nome") or it.get("descricao") or "").strip(),
                    "type": str(it.get("tipo") or "").strip() or "DESPESA",
                    "code": str(it.get("codigo") or "").strip() or None,
                }
                for it in items[:limit]
            ]
        if options.get("import_cost_centers", True):
            items, total = await self.list_centros_de_custo(page=1, page_size=fetch_size)
            counts["cost_centers"] = total
            samples["cost_centers"] = [
                {
                    "id": str(it.get("id") or ""),
                    "name": str(it.get("nome") or it.get("descricao") or "").strip(),
                    "code": str(it.get("codigo") or "").strip() or None,
                }
                for it in items[:limit]
            ]
        if options.get("import_payables", True):
            total_pay, pay_samples = await self._preview_parcelas_across_windows(
                self.list_contas_a_pagar,
                date_from=date_from,
                date_to=date_to,
                status_filter=status_filter,
                limit=limit,
            )
            counts["payables"] = total_pay
            samples["payables"] = pay_samples
        if options.get("import_receivables", True):
            total_rec, rec_samples = await self._preview_parcelas_across_windows(
                self.list_contas_a_receber,
                date_from=date_from,
                date_to=date_to,
                status_filter=status_filter,
                limit=limit,
            )
            counts["receivables"] = total_rec
            samples["receivables"] = rec_samples
        if options.get("import_transfers", True):
            total_trf, trf_samples = await self._preview_transferencias_across_windows(
                date_from=date_from,
                date_to=date_to,
                limit=limit,
            )
            counts["transfers"] = total_trf
            samples["transfers"] = trf_samples
        return counts, samples

    async def preview_counts(self, options: dict[str, Any]) -> dict[str, int]:
        counts, _ = await self.preview_summary(options, sample_limit=1)
        return counts


def _sanitize_parcela_sample(item: dict[str, Any]) -> dict[str, Any]:
    party = item.get("cliente") or item.get("fornecedor") or item.get("pessoa") or {}
    raw_evento = item.get("evento")
    evento: dict[str, Any] = raw_evento if isinstance(raw_evento, dict) else {}
    raw_val = item.get("valor_composicao") or item.get("valor") or item.get("total") or 0.0
    if isinstance(raw_val, dict):
        raw_val = raw_val.get("valor_bruto") or raw_val.get("valor_liquido") or 0.0
    rateios = evento.get("rateio") or item.get("rateios") or item.get("categorias") or []
    first_cat = None
    if isinstance(rateios, list) and rateios and isinstance(rateios[0], dict):
        first_cat = rateios[0].get("nome_categoria") or (rateios[0].get("categoria") or {}).get("nome")
    return {
        "id": str(item.get("id") or item.get("id_parcela") or ""),
        "description": str(item.get("descricao") or evento.get("descricao") or "").strip(),
        "party_name": str(party.get("nome") or "").strip() if isinstance(party, dict) else None,
        "due_date": normalize_conta_azul_date(item.get("data_vencimento")) or str(item.get("data_vencimento") or ""),
        "amount": round(float(raw_val or 0.0), 2),
        "status": str(item.get("status") or "").strip() or None,
        "category_name": str(first_cat).strip() if first_cat else None,
    }


def _sanitize_transfer_sample(item: dict[str, Any]) -> dict[str, Any]:
    raw_origem = item.get("origem")
    origem: dict[str, Any] = raw_origem if isinstance(raw_origem, dict) else {}
    raw_destino = item.get("destino")
    destino: dict[str, Any] = raw_destino if isinstance(raw_destino, dict) else {}
    raw_orig_acc = origem.get("conta_financeira")
    orig_acc: dict[str, Any] = raw_orig_acc if isinstance(raw_orig_acc, dict) else {}
    raw_dest_acc = destino.get("conta_financeira")
    dest_acc: dict[str, Any] = raw_dest_acc if isinstance(raw_dest_acc, dict) else {}
    raw_orig_comp = origem.get("composicao_valor")
    orig_comp: dict[str, Any] = raw_orig_comp if isinstance(raw_orig_comp, dict) else {}
    raw_val = item.get("valor") or orig_comp.get("valor_liquido") or orig_comp.get("valor_bruto") or 0.0
    return {
        "id": str(item.get("id") or ""),
        "description": str(item.get("descricao") or "Transferência entre contas").strip(),
        "from_account": str(orig_acc.get("nome") or "").strip() or None,
        "to_account": str(dest_acc.get("nome") or "").strip() or None,
        "date": normalize_conta_azul_date(item.get("data") or origem.get("data")) or "",
        "amount": round(float(raw_val or 0.0), 2),
    }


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
        return "2015-01-01", (today + timedelta(days=3650)).isoformat()
    # Padrão: último ano até 1 ano à frente (abrange títulos recentes e a vencer)
    return (today - timedelta(days=365)).isoformat(), (today + timedelta(days=365)).isoformat()
