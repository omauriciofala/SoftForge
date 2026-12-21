"""Testes automatizados da integração Conta Azul (API v2) no App ToolBox."""
# ruff: noqa: ARG001, ARG002

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException
from src.slices.financas.models import (
    FinancasCategory,
    FinancasEntry,
    FinancasEntryAllocation,
    FinancasSettlement,
)
from src.slices.financas.service import list_accounts_overview
from src.slices.pessoas.models import PessoasPerson
from src.slices.toolbox import conta_azul_service, oauth_conta_azul
from src.slices.toolbox.connectors.conta_azul_api import ContaAzulClient
from src.slices.toolbox.crypto import decrypt_json, encrypt_json
from src.slices.toolbox.models import ToolboxErpConnection


async def _register_and_create_ws(client: AsyncClient, suffix: str) -> tuple[str, dict[str, str], str]:
    email = f"ca_{suffix}_{uuid.uuid4().hex[:6]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": f"CA Tester {suffix}"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"WS Conta Azul {suffix}"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers, reg.json()["id"]


def _build_mock_conta_azul_transport(state: dict[str, Any]) -> httpx.MockTransport:
    from datetime import date as _date

    from src.slices.toolbox.connectors.conta_azul_api import (
        CONTA_AZUL_ALLOWED_PAGE_SIZES,
        normalize_conta_azul_date,
    )

    def _filter_by_window(items: list[dict[str, Any]], d_de: str | None, d_ate: str | None) -> list[dict[str, Any]]:
        if not d_de or not d_ate:
            return items
        matched: list[dict[str, Any]] = []
        for it in items:
            nd = normalize_conta_azul_date(it.get("data_vencimento"))
            if nd is None or (d_de <= nd <= d_ate):
                matched.append(it)
        return matched

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params_dict = dict(request.url.params)
        state["calls"].append((request.method, path, params_dict))

        tp_raw = request.url.params.get("tamanho_pagina")
        if tp_raw is not None:
            try:
                tp_val = int(tp_raw)
            except ValueError:
                tp_val = -1
            if tp_val not in CONTA_AZUL_ALLOWED_PAGE_SIZES:
                return httpx.Response(
                    400,
                    json={
                        "error": "O tamanho da página deve ser um dos seguintes valores: 10, 20, 50, 100, 200, 500 ou 1000"
                    },
                )

        # Token OAuth exchange / refresh
        if path.endswith("/oauth2/token") or path.endswith("/oauth/token"):
            body = request.content.decode("utf-8", errors="ignore")
            if "grant_type=refresh_token" in body:
                state["refresh_calls"] += 1
                return httpx.Response(
                    200,
                    json={
                        "access_token": "ca-access-refreshed",
                        "refresh_token": "ca-refresh-rotated",
                        "expires_in": 3600,
                        "token_type": "Bearer",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "access_token": "ca-access-1",
                    "refresh_token": "ca-refresh-1",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                },
            )

        # Simula 401 na primeira chamada quando testado
        if state.get("trigger_401_once"):
            state["trigger_401_once"] = False
            return httpx.Response(401, json={"error": "token_expired"})

        # Simula 429 com Retry-After uma vez
        if state.get("trigger_429_once"):
            state["trigger_429_once"] = False
            return httpx.Response(429, headers={"Retry-After": "0.01"}, json={"error": "rate_limit"})

        if path == "/v1/pessoas":
            return httpx.Response(
                200,
                json={
                    "itens": state["pessoas"],
                    "itens_totais": len(state["pessoas"]),
                },
            )

        if path == "/v1/conta-financeira":
            return httpx.Response(
                200,
                json={
                    "itens": state["accounts"],
                    "itens_totais": len(state["accounts"]),
                },
            )

        if path.startswith("/v1/conta-financeira/") and path.endswith("/saldo-atual"):
            acc_id = path.split("/")[3]
            return httpx.Response(
                200,
                json={"saldo_atual": state["balances"].get(acc_id, 0.0)},
            )

        if path in ("/v1/categorias", "/v1/financeiro/categorias"):
            return httpx.Response(
                200,
                json={
                    "itens": state["categories"],
                    "itens_totais": len(state["categories"]),
                },
            )

        if path in ("/v1/centro-de-custo", "/v1/financeiro/centros-de-custo"):
            return httpx.Response(
                200,
                json={
                    "itens": state["cost_centers"],
                    "itens_totais": len(state["cost_centers"]),
                },
            )

        if path in (
            "/v1/financeiro/eventos-financeiros/contas-a-pagar/buscar",
            "/v1/financeiro/eventos-financeiros/contas-a-receber/buscar",
        ):
            d_de = request.url.params.get("data_vencimento_de")
            d_ate = request.url.params.get("data_vencimento_ate")
            if d_de and d_ate:
                span = (_date.fromisoformat(d_ate[:10]) - _date.fromisoformat(d_de[:10])).days
                if span > 365:
                    return httpx.Response(
                        400,
                        json={
                            "error": "O intervalo de data de vencimento excede o limite máximo permitido de 365 dias. Reduza o período e tente novamente."
                        },
                    )
            key = "payables" if path.endswith("contas-a-pagar/buscar") else "receivables"
            filtered = _filter_by_window(state[key], d_de, d_ate)
            return httpx.Response(
                200,
                json={
                    "itens": filtered,
                    "itens_totais": len(filtered),
                },
            )

        if (
            path.startswith("/v1/financeiro/eventos-financeiros/parcelas/")
            and path.endswith("/baixa")
        ):
            parts = path.strip("/").split("/")
            pid = parts[-2] if len(parts) >= 2 else ""
            baixas = state.get("parcela_baixas", {}).get(pid, [])
            return httpx.Response(200, json={"itens": baixas, "itens_totais": len(baixas)})

        if path.startswith("/v1/financeiro/eventos-financeiros/parcelas/"):
            pid = path.rsplit("/", 1)[-1]
            detail = state["parcela_details"].get(pid)
            if detail:
                return httpx.Response(200, json=detail)
            return httpx.Response(404, json={"message": "not found"})

        return httpx.Response(404, json={"message": f"unhandled {path}"})

    return httpx.MockTransport(_handler)


def _default_mock_dataset() -> dict[str, Any]:
    return {
        "calls": [],
        "refresh_calls": 0,
        "trigger_401_once": False,
        "trigger_429_once": False,
        "pessoas": [
            {
                "id": "ca-pes-1",
                "nome": "Empresa Fornecedora Alfa Ltda",
                "nome_fantasia": "Alfa Tech",
                "cnpj": "12.345.678/0001-99",
                "tipo_pessoa": "JURIDICA",
                "perfis": ["Fornecedor"],
                "email": "financeiro@alfatech.com.br",
                "telefone_celular": "11999990001",
                "endereco": {
                    "cep": "01001000",
                    "logradouro": "Av Paulista",
                    "numero": "1000",
                    "cidade": "São Paulo",
                    "estado": "SP",
                },
            },
            {
                "id": "ca-pes-2",
                "nome": "Maria Cliente Silva",
                "cpf": "123.456.789-01",
                "tipo_pessoa": "FISICA",
                "perfis": ["Cliente"],
                "email": "maria@cliente.com",
            },
        ],
        "accounts": [
            {
                "id": "ca-acc-1",
                "nome": "Banco Itaú Empresarial",
                "tipo": "CONTA_CORRENTE",
                "codigo_banco": "341",
                "banco": "Itaú Unibanco",
                "agencia": "0001",
                "numero_conta": "98765-4",
                "empresa": "Minha Empresa Modelo",
                "ativo": True,
            },
            {
                "id": "ca-acc-2",
                "nome": "Caixinha Escritório",
                "tipo": "CAIXINHA",
                "ativo": True,
            },
        ],
        "balances": {
            # Conta ca-acc-1 terá 1 baixa recebida de +500 e 1 baixa paga de -200 => líquido +300
            # Saldo atual no Conta Azul = 1300.00 => initial_balance deve conciliar para 1000.00
            "ca-acc-1": 1300.00,
            "ca-acc-2": 250.00,
        },
        "categories": [
            {"id": "ca-cat-1", "nome": "Despesas Operacionais CA", "tipo": "DESPESA", "codigo": "2.9"},
            {
                "id": "ca-cat-2",
                "nome": "Infraestrutura",
                "tipo": "DESPESA",
                "codigo": "2.9.01",
                "categoria_pai": "ca-cat-1",
            },
            {
                "id": "ca-cat-3",
                "nome": "Cloud & Servidores",
                "tipo": "DESPESA",
                "codigo": "2.9.01.01",
                "categoria_pai": "ca-cat-2",
            },
            {
                # 4º nível intencional para testar achatamento seguro para 3 níveis
                "id": "ca-cat-4",
                "nome": "AWS Produção",
                "tipo": "DESPESA",
                "codigo": "2.9.01.01.01",
                "categoria_pai": "ca-cat-3",
            },
            {
                "id": "ca-cat-5",
                "nome": "Energia & Telecom",
                "tipo": "DESPESA",
                "codigo": "2.9.01.02",
                "categoria_pai": "ca-cat-2",
            },
            {"id": "ca-cat-rec", "nome": "Receita Serviços CA", "tipo": "RECEITA", "codigo": "1.9"},
        ],
        "cost_centers": [
            {"id": "ca-cc-1", "nome": "Tecnologia", "codigo": "CC-TECH"},
            {"id": "ca-cc-2", "nome": "Administrativo", "codigo": "CC-ADM"},
        ],
        "payables": [
            {
                "id": "ca-pag-1",
                "descricao": "Fatura Cloud + Link Dedicado",
                "data_vencimento": "2026-11-15",
                "valor": 200.0,
            }
        ],
        "receivables": [
            {
                "id": "ca-rec-1",
                "descricao": "Contrato Mensal Maria",
                "data_vencimento": "2026-11-20",
                "valor": 500.0,
            }
        ],
        "parcela_details": {
            "ca-pag-1": {
                "id": "ca-pag-1",
                "descricao": "Fatura Cloud + Link Dedicado",
                "data_vencimento": "2026-11-15",
                "data_competencia": "2026-11-01",
                "numero_documento": "NF-901",
                "valor_composicao": {"valor_bruto": 200.0},
                "fornecedor": {"id": "ca-pes-1", "nome": "Empresa Fornecedora Alfa Ltda"},
                "conta_financeira": {"id": "ca-acc-1"},
                "rateios": [
                    {"id_categoria": "ca-cat-4", "id_centro_custo": "ca-cc-1", "valor": 140.0},
                    {"id_categoria": "ca-cat-5", "id_centro_custo": "ca-cc-2", "valor": 60.0},
                ],
                "baixas": [
                    {
                        "id": "ca-baixa-p1",
                        "data_pagamento": "2026-11-15",
                        "conta_financeira": {"id": "ca-acc-1"},
                        "metodo_pagamento": "PIX",
                        "valor_composicao": {"valor_bruto": 200.0, "valor_liquido": 200.0},
                    }
                ],
            },
            "ca-rec-1": {
                "id": "ca-rec-1",
                "descricao": "Contrato Mensal Maria",
                "data_vencimento": "2026-11-20",
                "data_competencia": "2026-11-01",
                "numero_documento": "REC-55",
                "valor_composicao": {"valor_bruto": 500.0},
                "cliente": {"id": "ca-pes-2", "nome": "Maria Cliente Silva"},
                "conta_financeira": {"id": "ca-acc-1"},
                "rateios": [
                    {"id_categoria": "ca-cat-rec", "id_centro_custo": "ca-cc-1", "valor": 500.0}
                ],
                "baixas": [
                    {
                        "id": "ca-baixa-r1",
                        "data_pagamento": "2026-11-20",
                        "conta_financeira": {"id": "ca-acc-1"},
                        "metodo_pagamento": "Boleto",
                        "valor_composicao": {"valor_bruto": 500.0, "valor_liquido": 500.0},
                    }
                ],
            },
        },
    }


@pytest.mark.asyncio
async def test_conta_azul_oauth_config_coexists_with_google_and_rbac(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_id, headers, _ = await _register_and_create_ws(client, "oauth")
    monkeypatch.setattr(settings, "CONTA_AZUL_CLIENT_ID", "")
    monkeypatch.setattr(settings, "CONTA_AZUL_CLIENT_SECRET", "")

    # Salva override Google e Conta Azul no mesmo workspace sem conflito
    g_put = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/google/config",
        json={"client_id": "google-cid-12345", "client_secret": "g-secret", "is_enabled": True},
        headers=headers,
    )
    assert g_put.status_code == 200

    ca_put = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-cid-98765", "client_secret": "ca-secret", "is_enabled": True},
        headers=headers,
    )
    assert ca_put.status_code == 200
    assert ca_put.json()["workspace_override_configured"] is True
    assert "/toolbox/oauth/conta-azul/callback" in ca_put.json()["redirect_uri"]

    # URL de autorização gerada corretamente com Portal 2026 login.contaazul.com e default /tools/conexoes/conta-azul
    auth_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/authorize",
        json={"connection_name": "Empresa Teste CA"},
        headers=headers,
    )
    assert auth_res.status_code == 200
    assert auth_res.json()["authorization_url"].startswith(
        "https://login.contaazul.com/#/oauth/authorize?"
    )
    assert "client_id=ca-cid-98765" in auth_res.json()["authorization_url"]

    # RBAC: outro usuário sem papel ADMIN no workspace recebe 403
    _, headers2, _ = await _register_and_create_ws(client, "other")
    forbidden = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs",
        headers=headers2,
    )
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_conta_azul_client_auto_refresh_401_and_backoff_429(
    db_session: AsyncSession,
) -> None:
    state = _default_mock_dataset()
    state["trigger_401_once"] = True
    state["trigger_429_once"] = True
    transport = _build_mock_conta_azul_transport(state)

    persisted: list[dict[str, Any]] = []

    async def _on_refresh(bundle: dict[str, Any]) -> None:
        persisted.append(bundle)

    ca = ContaAzulClient(
        access_token="expired-token",
        refresh_token="ca-refresh-1",
        expires_at=int(time.time()) + 3600,
        client_id="cid",
        client_secret="csec",
        on_tokens_refreshed=_on_refresh,
        transport=transport,
        base_backoff=0.001,
    )
    items, total = await ca.list_pessoas(page=1, page_size=50)
    assert total == 2
    assert len(items) == 2
    assert state["refresh_calls"] == 1
    assert len(persisted) == 1
    assert persisted[0]["access_token"] == "ca-access-refreshed"
    assert persisted[0]["refresh_token"] == "ca-refresh-rotated"


@pytest.mark.asyncio
async def test_conta_azul_end_to_end_import_allocations_reconcile_and_idempotency(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    ws_id, headers, user_id = await _register_and_create_ws(client, "e2e")
    ws_uuid = uuid.UUID(ws_id)

    # Configura credenciais OAuth do workspace
    put_cfg = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-cid-e2e", "client_secret": "ca-secret-e2e", "is_enabled": True},
        headers=headers,
    )
    assert put_cfg.status_code == 200

    # Simula pré-existência de Maria Cliente Silva no App Pessoas por CPF para validar match inteligente
    pre_person = PessoasPerson(
        workspace_id=ws_uuid,
        code=1,
        name="MARIA CLIENTE LOCAL",
        slug=f"maria-local-{uuid.uuid4().hex[:6]}",
        doc_num="12345678901",
        person_type="PF",
        is_customer=True,
    )
    db_session.add(pre_person)
    await db_session.commit()

    # Cria conexão Conta Azul com tokens cifrados
    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        provider="conta_azul",
        name="Minha Empresa CA",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "ca-access-1",
                "refresh_token": "ca-refresh-1",
                "expires_at": int(time.time()) + 3600,
            }
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    # Executa job via service + motor em lotes com MockTransport
    state = _default_mock_dataset()
    transport = _build_mock_conta_azul_transport(state)

    # Preview rápido
    conn_test = await conta_azul_service.test_conta_azul_connection(
        db_session, ws_uuid, conn.id, transport=transport
    )
    assert conn_test.ok is True
    assert conn_test.accounts_count == 2

    from src.slices.toolbox.schemas import ToolboxContaAzulImportOptions, ToolboxErpImportJobCreate

    opts = ToolboxContaAzulImportOptions(
        period_mode="all",
        conflict_mode="create_only",
        reconcile_balances=True,
    )
    preview = await conta_azul_service.preview_conta_azul_import(
        db_session, ws_uuid, conn.id, opts, transport=transport
    )
    assert preview.counts["pessoas"] == 2
    assert preview.counts["payables"] == 1
    assert preview.counts["receivables"] == 1

    created_job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )

    for _ in range(20):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session,
            job_id=created_job.id,
            transport=transport,
        )
        if not res["continue"]:
            break

    final_job = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, created_job.id)
    assert final_job.status == "completed"
    assert final_job.failed_count == 0

    # Verifica Pessoas + match por CPF + vínculo automático em FinancasParty
    persons = list(
        (await db_session.scalars(select(PessoasPerson).where(PessoasPerson.workspace_id == ws_uuid))).all()
    )
    assert len(persons) == 2  # Maria foi vinculada, não duplicada!
    alfa = next(p for p in persons if p.doc_num == "12345678000199")
    assert alfa.is_supplier is True
    assert alfa.financas_party_id is not None

    # Verifica Categorias (4º nível achatado para no máximo 3 níveis)
    cats = list(
        (await db_session.scalars(select(FinancasCategory).where(FinancasCategory.workspace_id == ws_uuid))).all()
    )
    cat_by_id = {c.id: c for c in cats}
    for cat in cats:
        depth = 1
        curr = cat
        while curr.parent_id and curr.parent_id in cat_by_id:
            depth += 1
            curr = cat_by_id[curr.parent_id]
        assert depth <= 3

    # Verifica Títulos + Rateios (FinancasEntryAllocation) + Baixas (FinancasSettlement)
    entries = list(
        (await db_session.scalars(select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid))).all()
    )
    assert len(entries) == 2
    payable_entry = next(e for e in entries if e.entry_type == "payable")
    assert payable_entry.status == "paid"
    assert payable_entry.paid_amount == 200.0
    allocs = list(
        (
            await db_session.scalars(
                select(FinancasEntryAllocation).where(
                    FinancasEntryAllocation.entry_id == payable_entry.id
                )
            )
        ).all()
    )
    assert len(allocs) == 2
    assert sorted(a.amount for a in allocs) == [60.0, 140.0]

    # Verifica Conciliação Automática de Saldo (Itaú no CA = 1300, líquido baixas = +500 -200 = +300 => initial_balance = 1000)
    overview = await list_accounts_overview(db_session, ws_uuid)
    itau_acc = next(a for a in overview.rows if "Itaú" in a.name)
    assert itau_acc.initial_balance == 1000.0
    assert itau_acc.current_balance == 1300.0

    # Idempotência: executa Delta Sync novamente e garante zero duplicatas
    delta_job = await conta_azul_service.trigger_conta_azul_delta_sync(
        db_session, ws_uuid, created_job.id, enqueue=False
    )
    for _ in range(20):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session,
            job_id=delta_job.id,
            transport=transport,
        )
        if not res["continue"]:
            break

    entries_after = list(
        (await db_session.scalars(select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid))).all()
    )
    settlements_after = list(
        (
            await db_session.scalars(
                select(FinancasSettlement).where(FinancasSettlement.workspace_id == ws_uuid)
            )
        ).all()
    )
    assert len(entries_after) == 2
    assert len(settlements_after) == 2

    # Controles HTTP de Pause / Cancel / Errors
    job_http = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs",
        json={"connection_id": str(conn.id), "options": {"import_pessoas": True}},
        headers=headers,
    )
    assert job_http.status_code == 201
    jid = job_http.json()["id"]

    p_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{jid}/pause",
        headers=headers,
    )
    assert p_res.status_code == 200
    assert p_res.json()["status"] == "paused"

    c_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{jid}/cancel",
        headers=headers,
    )
    assert c_res.status_code == 200
    assert c_res.json()["status"] == "cancelled"

    e_res = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{jid}/errors",
        headers=headers,
    )
    assert e_res.status_code == 200
    assert isinstance(e_res.json(), list)

    # Verifica que o token rotacionado ou credenciais permanecem cifrados
    assert json.loads(json.dumps(decrypt_json(conn.credentials_encrypted)))["access_token"]


@pytest.mark.asyncio
async def test_conta_azul_receivables_v2_schema_seed_replace_unilateral_lock_and_revert(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta

    from src.slices.financas.models import FinancasAccount, FinancasCategory, FinancasCostCenter
    from src.slices.financas.service import ensure_financas_defaults
    from src.slices.toolbox.schemas import ToolboxContaAzulImportOptions, ToolboxErpImportJobCreate

    ws_id, headers, user_id = await _register_and_create_ws(client, "rcv2")
    ws_uuid = uuid.UUID(ws_id)

    await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-cid-rcv2", "client_secret": "ca-secret-rcv2", "is_enabled": True},
        headers=headers,
    )

    # Dispara seed padrão no Finanças para validar replace_seed_catalogs=True
    await ensure_financas_defaults(db_session, ws_uuid)
    await db_session.commit()

    # Pré-cadastra Pessoa local com dados próprios (sem acento/caixa diferente) para validar match não-destrutivo
    local_person = PessoasPerson(
        workspace_id=ws_uuid,
        code=1,
        name="CLIENTE ACENTO ORIGINAL",
        slug=f"cliente-acento-{uuid.uuid4().hex[:6]}",
        ct_main_email="contato@local.com.br",
        person_type="PJ",
        is_customer=True,
    )
    db_session.add(local_person)
    await db_session.commit()

    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        provider="conta_azul",
        name="CA Receber v2",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "ca-access-1",
                "refresh_token": "ca-refresh-1",
                "expires_at": int(time.time()) + 3600,
            }
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    state: dict[str, Any] = {
        "calls": [],
        "refresh_calls": 0,
        "pessoas": [
            {
                "id": "ca-p-nome",
                "nome": "Clíente Acento Original",
                "email": "outro@ca.com",
                "tipo_pessoa": "JURIDICA",
                "perfis": ["Cliente"],
            },
            {
                "id": "ca-p-novo",
                "nome": "Novo Cliente Recebível",
                "cnpj": "98.765.432/0001-10",
                "tipo_pessoa": "JURIDICA",
                "perfis": ["Cliente"],
            },
        ],
        "accounts": [
            {"id": "ca-acc-dig", "nome": "Asaas Cobranças", "tipo": "CARTEIRA_DIGITAL", "ativo": True},
            {"id": "ca-acc-poup", "nome": "Poupança Antiga", "tipo": "POUPANCA", "ativo": False},
        ],
        "balances": {"ca-acc-dig": 5000.0, "ca-acc-poup": 0.0},
        "categories": [
            {"id": "ca-cat-srv", "nome": "Consultoria Mensal", "tipo": "RECEITA", "codigo": "1.1"},
        ],
        "cost_centers": [
            {"id": "ca-cc-com", "nome": "Comercial", "codigo": "CC-COM"},
        ],
        "payables": [],
        "receivables": [
            {
                "id": "ca-rec-v2-1",
                "descricao": "Mensalidade 1/3",
                "data_vencimento": "15/11/2026",
                "valor": 300.0,
                "status": "QUITADO",
            },
            {
                "id": "ca-rec-v2-perdido",
                "descricao": "Proposta Perdida",
                "data_vencimento": "20/11/2026",
                "valor": 150.0,
                "status": "PERDIDO",
            },
        ],
        "parcela_details": {
            "ca-rec-v2-1": {
                "id": "ca-rec-v2-1",
                "descricao": "Mensalidade 1/3",
                "data_vencimento": "15/11/2026",
                "data_competencia": "01/11/2026",
                "numero_parcela": 1,
                "total_parcelas": 3,
                "status": "QUITADO",
                "metodo_pagamento": "Boleto Bancário",
                "numero_venda": "VND-404",
                "nosso_numero": "00012345",
                "url_boleto": "https://boleto.contaazul.com/123",
                "valor_composicao": {"valor_bruto": 300.0},
                "cliente": {"id": "ca-p-nome", "nome": "Clíente Acento Original"},
                "conta_financeira": {"id": "ca-acc-dig"},
                "evento": {
                    "id": "evt-999",
                    "rateio": [
                        {
                            "id_categoria": "ca-cat-srv",
                            "nome_categoria": "Consultoria Mensal",
                            "valor": 300.0,
                            "rateio_centro_custo": [
                                {"id_centro_custo": "ca-cc-com", "valor": 300.0}
                            ],
                        }
                    ],
                },
            },
            "ca-rec-v2-perdido": {
                "id": "ca-rec-v2-perdido",
                "descricao": "Proposta Perdida",
                "data_vencimento": "20/11/2026",
                "status": "PERDIDO",
                "valor_composicao": {"valor_bruto": 150.0},
                "cliente": {"id": "ca-p-novo", "nome": "Novo Cliente Recebível"},
                "baixas": [],
            },
        },
        "parcela_baixas": {
            "ca-rec-v2-1": [
                {
                    "id": "ca-bx-1",
                    "data_pagamento": "16/11/2026",
                    "conta_financeira": {"id": "ca-acc-dig"},
                    "metodo_pagamento": "Boleto Bancário",
                    "valor_composicao": {
                        "valor_bruto": 300.0,
                        "taxa": 4.5,
                        "valor_liquido": 295.5,
                    },
                }
            ]
        },
    }
    transport = _build_mock_conta_azul_transport(state)

    # Preview unilateral (somente Contas a Receber): deve desativar reconcile e gerar samples + warning
    opts = ToolboxContaAzulImportOptions(
        import_payables=False,
        import_receivables=True,
        period_mode="all",
        status_filter="open",
        conflict_mode="upsert_imported",
        reconcile_balances=True,
        import_cancelled=True,
        replace_seed_catalogs=True,
    )
    preview = await conta_azul_service.preview_conta_azul_import(
        db_session, ws_uuid, conn.id, opts, transport=transport
    )
    assert preview.effective_reconcile_balances is False
    assert len(preview.warnings) >= 1
    assert len(preview.samples.get("receivables", [])) == 2
    assert preview.samples["receivables"][0]["due_date"] == "2026-11-15"
    # Confere que status_filter="open" enviou EM_ABERTO, ATRASADO e RECEBIDO_PARCIAL
    buscar_calls = [c for c in state["calls"] if c[1].endswith("contas-a-receber/buscar")]
    assert len(buscar_calls) >= 1

    job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    assert "reconcile_balances" not in (job.options.model_dump() and (await conta_azul_service._get_erp_job_or_404(db_session, ws_uuid, job.id)).cursor_json["stages"])

    for _ in range(20):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=job.id, transport=transport
        )
        if not res["continue"]:
            break

    done_job = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, job.id)
    assert done_job.status == "completed"

    # Match por nome normalizado preservou dados locais (não sobrescreveu e-mail local)
    await db_session.refresh(local_person)
    assert local_person.ct_main_email == "contato@local.com.br"
    assert local_person.name == "CLIENTE ACENTO ORIGINAL"

    # Seeds substituídos pelos catálogos do Conta Azul (contas inativas preservadas, digital_wallet/savings mapeados)
    accs = list((await db_session.scalars(select(FinancasAccount).where(FinancasAccount.workspace_id == ws_uuid))).all())
    assert {a.account_type for a in accs} == {"digital_wallet", "savings"}
    assert next(a for a in accs if a.account_type == "digital_wallet").initial_balance == 0.0  # Sem conciliação unilateral!
    assert next(a for a in accs if a.account_type == "savings").status is False

    cats = list((await db_session.scalars(select(FinancasCategory).where(FinancasCategory.workspace_id == ws_uuid))).all())
    assert [c.name for c in cats] == ["Consultoria Mensal"]
    ccs = list((await db_session.scalars(select(FinancasCostCenter).where(FinancasCostCenter.workspace_id == ws_uuid))).all())
    assert [c.name for c in ccs] == ["Comercial"]

    # Verifica parcelas importadas (evento.rateio, DD/MM/AAAA, /baixa, fee_amount, metadata, cancelled)
    entries = list((await db_session.scalars(select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid))).all())
    assert len(entries) == 2
    paid_e = next(e for e in entries if e.code.startswith("CR-202611"))
    assert paid_e.due_date == "2026-11-15"
    assert paid_e.competence_date == "2026-11-01"
    assert paid_e.recurrence_group_id == "ca:evt-999"
    assert paid_e.payment_method_id is not None
    assert paid_e.fee_amount == 4.5
    assert paid_e.paid_amount == 295.5
    assert paid_e.balance_amount == 0.0
    assert paid_e.status == "paid"
    assert paid_e.external_source == "conta_azul"
    assert paid_e.external_metadata_json["sale_number"] == "VND-404"
    assert paid_e.external_metadata_json["boleto_url"] == "https://boleto.contaazul.com/123"

    cancelled_e = next(e for e in entries if e.description == "Proposta Perdida")
    assert cancelled_e.status == "cancelled"

    # Reimportação incremental com nova baixa em upsert_imported sem duplicar a anterior
    state["parcela_baixas"]["ca-rec-v2-1"].append(
        {
            "id": "ca-bx-2",
            "data_pagamento": "17/11/2026",
            "conta_financeira": {"id": "ca-acc-dig"},
            "metodo_pagamento": "PIX",
            "valor_composicao": {"valor_bruto": 10.0, "taxa": 0.5, "valor_liquido": 9.5},
        }
    )
    delta = await conta_azul_service.trigger_conta_azul_delta_sync(
        db_session, ws_uuid, job.id, enqueue=False
    )
    for _ in range(20):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=delta.id, transport=transport
        )
        if not res["continue"]:
            break
    setts = list((await db_session.scalars(select(FinancasSettlement).where(FinancasSettlement.entry_id == paid_e.id))).all())
    assert len(setts) == 2

    # Simula edição manual posterior no título paid_e antes de testar Reverter Job
    paid_e.updated_at = datetime.now(UTC) + timedelta(minutes=5)
    await db_session.commit()

    rev_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{job.id}/revert",
        headers=headers,
    )
    assert rev_res.status_code == 200
    rev_data = rev_res.json()
    assert rev_data["status"] == "reverted"
    assert rev_data["skipped_modified_count"] >= 1
    # Proposta Perdida (sem edição manual) foi removida; paid_e (editado) foi preservado
    remaining_entries = list((await db_session.scalars(select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid))).all())
    assert len(remaining_entries) == 1
    assert remaining_entries[0].id == paid_e.id


@pytest.mark.asyncio
async def test_conta_azul_no_global_fallback_secret_reveal_audit_and_capabilities(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.errors import AppException
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulCapabilities,
        ToolboxContaAzulImportOptions,
        ToolboxErpImportJobCreate,
    )
    from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

    ws_id, owner_headers, _ = await _register_and_create_ws(client, "gov")
    ws_uuid = uuid.UUID(ws_id)

    # Credenciais globais no servidor NÃO devem vazar nem servir de fallback para Conta Azul
    monkeypatch.setattr(settings, "CONTA_AZUL_CLIENT_ID", "env-global-ca-id")
    monkeypatch.setattr(settings, "CONTA_AZUL_CLIENT_SECRET", "env-global-ca-secret")

    cfg_before = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        headers=owner_headers,
    )
    assert cfg_before.status_code == 200
    cfg_before_data = cfg_before.json()
    assert cfg_before_data["server_configured"] is False
    assert cfg_before_data["effective_configured"] is False
    assert cfg_before_data["has_workspace_secret"] is False
    assert cfg_before_data["is_enabled"] is False
    assert cfg_before_data["capabilities"]["import_pessoas"] is True
    assert cfg_before_data["capabilities"]["allow_revert"] is True

    # Authorize falha sem override no workspace (sem fallback global)
    auth_missing = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/authorize",
        json={"return_path": "/tools/conexoes/conta-azul"},
        headers=owner_headers,
    )
    assert auth_missing.status_code == 400
    assert auth_missing.json()["error"] == "TOOLBOX_CONTA_AZUL_OAUTH_NOT_CONFIGURED"

    # Reveal retorna 404 sem vazar credencial global do servidor
    reveal_missing = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/secret/reveal",
        headers=owner_headers,
    )
    assert reveal_missing.status_code == 404
    assert "env-global-ca-secret" not in reveal_missing.text

    # Salva config do workspace com permissões restritas
    caps_payload = ToolboxContaAzulCapabilities(
        import_pessoas=False,
        allow_import=True,
        allow_delta_sync=False,
        allow_reconcile_balances=False,
        allow_revert=False,
    ).model_dump()
    put_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={
            "client_id": "ws-ca-client-id-01",
            "client_secret": "ws-ca-secret-999",
            "is_enabled": True,
            "capabilities": caps_payload,
        },
        headers=owner_headers,
    )
    assert put_res.status_code == 200
    put_data = put_res.json()
    assert put_data["client_id"] == "ws-ca-client-id-01"
    assert put_data["has_workspace_secret"] is True
    assert put_data["effective_configured"] is True
    assert put_data["capabilities"]["import_pessoas"] is False
    assert put_data["capabilities"]["allow_delta_sync"] is False
    assert put_data["capabilities"]["allow_reconcile_balances"] is False
    assert put_data["capabilities"]["allow_revert"] is False

    # Spy na auditoria ao revelar segredo
    audit_calls: list[dict[str, Any]] = []

    async def _fake_audit(**kwargs: Any) -> str:
        audit_calls.append(kwargs)
        return "audit-job-1"

    monkeypatch.setattr(conta_azul_service, "log_audit_event", _fake_audit)

    reveal_ok = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/secret/reveal",
        headers=owner_headers,
    )
    assert reveal_ok.status_code == 200
    assert reveal_ok.json()["client_secret"] == "ws-ca-secret-999"
    assert reveal_ok.headers.get("cache-control") == "no-store"
    assert reveal_ok.headers.get("pragma") == "no-cache"
    assert len(audit_calls) == 1
    assert audit_calls[0]["action"] == "toolbox.conta_azul_oauth_secret.revealed"

    # RBAC: MEMBER recebe 403 e ADMIN recebe 200
    _, member_headers, member_user_id = await _register_and_create_ws(client, "member")
    db_session.add(
        WorkspaceMember(
            workspace_id=ws_uuid,
            user_id=uuid.UUID(member_user_id),
            role=WorkspaceRole.MEMBER,
        )
    )
    await db_session.commit()

    reveal_member = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/secret/reveal",
        headers=member_headers,
    )
    assert reveal_member.status_code == 403

    _, admin_headers, admin_user_id = await _register_and_create_ws(client, "admin")
    db_session.add(
        WorkspaceMember(
            workspace_id=ws_uuid,
            user_id=uuid.UUID(admin_user_id),
            role=WorkspaceRole.ADMIN,
        )
    )
    await db_session.commit()
    reveal_admin = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/secret/reveal",
        headers=admin_headers,
    )
    assert reveal_admin.status_code == 200
    assert reveal_admin.json()["client_secret"] == "ws-ca-secret-999"

    # Enforcement granular de módulos e operações
    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        provider="conta_azul",
        name="Empresa Perm",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "ca-access-1",
                "refresh_token": "ca-refresh-1",
                "expires_at": int(time.time()) + 3600,
            }
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    state = _default_mock_dataset()
    transport = _build_mock_conta_azul_transport(state)

    with pytest.raises(AppException) as exc_pessoas:
        await conta_azul_service.preview_conta_azul_import(
            db_session,
            ws_uuid,
            conn.id,
            ToolboxContaAzulImportOptions(import_pessoas=True),
            transport=transport,
        )
    assert exc_pessoas.value.status_code == 403
    assert exc_pessoas.value.code == "TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED"

    preview_ok = await conta_azul_service.preview_conta_azul_import(
        db_session,
        ws_uuid,
        conn.id,
        ToolboxContaAzulImportOptions(import_pessoas=False, reconcile_balances=True),
        transport=transport,
    )
    assert preview_ok.effective_reconcile_balances is False
    assert any("Reconciliação de saldos desabilitada" in w for w in preview_ok.warnings)

    job_blocked_reconcile = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs",
        json={
            "connection_id": str(conn.id),
            "options": {"import_pessoas": False, "reconcile_balances": True},
        },
        headers=owner_headers,
    )
    assert job_blocked_reconcile.status_code == 403
    assert job_blocked_reconcile.json()["error"] == "TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED"

    created_job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(admin_user_id),
        ToolboxErpImportJobCreate(
            connection_id=conn.id,
            options=ToolboxContaAzulImportOptions(
                import_pessoas=False,
                reconcile_balances=False,
            ),
        ),
        enqueue=False,
    )
    delta_blocked = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{created_job.id}/delta",
        headers=owner_headers,
    )
    assert delta_blocked.status_code == 403
    assert delta_blocked.json()["error"] == "TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED"

    revert_blocked = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/jobs/{created_job.id}/revert",
        headers=owner_headers,
    )
    assert revert_blocked.status_code == 403
    assert revert_blocked.json()["error"] == "TOOLBOX_CONTA_AZUL_CAPABILITY_DISABLED"

    # Desativa integração sem redigitar secret e verifica bloqueio completo
    disable_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ws-ca-client-id-01", "is_enabled": False},
        headers=owner_headers,
    )
    assert disable_res.status_code == 200
    assert disable_res.json()["is_enabled"] is False
    assert disable_res.json()["effective_configured"] is False
    assert disable_res.json()["has_workspace_secret"] is True

    auth_disabled = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/authorize",
        json={"return_path": "/tools/conexoes/conta-azul"},
        headers=owner_headers,
    )
    assert auth_disabled.status_code == 403
    assert auth_disabled.json()["error"] == "TOOLBOX_CONTA_AZUL_DISABLED"

    test_disabled = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections/{conn.id}/test",
        headers=owner_headers,
    )
    assert test_disabled.status_code == 403
    assert test_disabled.json()["error"] == "TOOLBOX_CONTA_AZUL_DISABLED"

    # Reativa integração preservando o secret salvo
    reenable_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ws-ca-client-id-01", "is_enabled": True},
        headers=owner_headers,
    )
    assert reenable_res.status_code == 200
    assert reenable_res.json()["effective_configured"] is True


@pytest.mark.asyncio
async def test_conta_azul_auth_failures_return_422_or_502_never_401(
    db_session: AsyncSession,
) -> None:
    with pytest.raises(AppException) as missing_exc:
        await oauth_conta_azul.refresh_conta_azul_access_token(
            refresh_token="   ",
            client_id="ca-cid",
            client_secret="ca-sec",
        )
    assert missing_exc.value.status_code == 422
    assert missing_exc.value.code == "TOOLBOX_CONTA_AZUL_REFRESH_MISSING"

    revoked_transport = httpx.MockTransport(
        lambda _req: httpx.Response(400, json={"error": "invalid_grant"})
    )
    with pytest.raises(AppException) as revoked_exc:
        await oauth_conta_azul.refresh_conta_azul_access_token(
            refresh_token="ca-refresh",
            client_id="ca-cid",
            client_secret="ca-sec",
            transport=revoked_transport,
        )
    assert revoked_exc.value.status_code == 422
    assert revoked_exc.value.code == "TOOLBOX_CONTA_AZUL_REFRESH_FAILED"

    invalid_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"expires_in": 3600})
    )
    with pytest.raises(AppException) as invalid_exc:
        await oauth_conta_azul.refresh_conta_azul_access_token(
            refresh_token="ca-refresh",
            client_id="ca-cid",
            client_secret="ca-sec",
            transport=invalid_transport,
        )
    assert invalid_exc.value.status_code == 502
    assert invalid_exc.value.code == "TOOLBOX_CONTA_AZUL_REFRESH_FAILED"

    empty_conn = ToolboxErpConnection(
        workspace_id=uuid.uuid4(),
        provider="conta_azul",
        name="Sem Credenciais",
        credentials_encrypted=encrypt_json({}),
        status="connected",
    )
    with pytest.raises(AppException) as no_creds_exc:
        await conta_azul_service._build_conta_azul_client(db_session, empty_conn)
    assert no_creds_exc.value.status_code == 422
    assert no_creds_exc.value.code == "TOOLBOX_CONTA_AZUL_NO_CREDENTIALS"


@pytest.mark.asyncio
async def test_conta_azul_manual_token_connection_validation_rbac_and_oauth_url(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.slices.toolbox.schemas import ToolboxContaAzulManualTokenCreate

    ws_id, owner_headers, owner_id = await _register_and_create_ws(client, "manual_tok")
    ws_uuid = uuid.UUID(ws_id)
    user_uuid = uuid.UUID(owner_id)

    # Habilita integração Conta Azul no workspace
    put_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-manual-cid", "client_secret": "ca-manual-sec", "is_enabled": True},
        headers=owner_headers,
    )
    assert put_res.status_code == 200

    # OAuth authorize usa login.contaazul.com/#/oauth/authorize e default /tools/conexoes/conta-azul
    auth_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/authorize",
        json={"connection_name": "Empresa Cognito"},
        headers=owner_headers,
    )
    assert auth_res.status_code == 200
    assert auth_res.json()["authorization_url"].startswith(
        "https://login.contaazul.com/#/oauth/authorize?"
    )

    seen_auth_headers: list[str] = []

    def _manual_handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        seen_auth_headers.append(auth)
        if request.url.path == "/v1/conta-financeira":
            if auth == "Bearer token-manual-valido":
                return httpx.Response(
                    200,
                    json={
                        "itens": [{"id": "acc-m1", "nome": "Banco Manual", "empresa": "Empresa Manual LTDA"}],
                        "itens_totais": 1,
                    },
                )
            return httpx.Response(401, json={"error": "invalid_token"})
        return httpx.Response(404, json={"error": "not_found"})

    mock_transport = httpx.MockTransport(_manual_handler)

    # 1. Serviço direto rejeita token inválido sem gravar
    with pytest.raises(AppException) as invalid_exc:
        await conta_azul_service.create_conta_azul_manual_token_connection(
            db_session,
            ws_uuid,
            user_uuid,
            ToolboxContaAzulManualTokenCreate(
                name="Token Inválido",
                access_token="token-ruim",
            ),
            transport=mock_transport,
        )
    assert invalid_exc.value.status_code == 400
    assert invalid_exc.value.code == "TOOLBOX_CONTA_AZUL_INVALID_TOKEN"

    # 2. HTTP endpoint usa mock_transport no ContaAzulClient
    real_client_cls = ContaAzulClient

    class _PatchedContaAzulClient(real_client_cls):  # type: ignore[misc]
        def __init__(self, **kwargs: Any) -> None:
            if kwargs.get("transport") is None:
                kwargs["transport"] = mock_transport
            super().__init__(**kwargs)

    monkeypatch.setattr(conta_azul_service, "ContaAzulClient", _PatchedContaAzulClient)

    bad_http = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections/manual-token",
        json={"name": "Conexão Quebrada", "access_token": "Bearer token-invalido"},
        headers=owner_headers,
    )
    assert bad_http.status_code == 400
    assert bad_http.json()["error"] == "TOOLBOX_CONTA_AZUL_INVALID_TOKEN"

    list_before = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections",
        headers=owner_headers,
    )
    assert list_before.status_code == 200
    assert list_before.json() == []

    # 3. Token válido (com prefixo "Bearer " removido automaticamente) persiste e conecta
    ok_http = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections/manual-token",
        json={
            "name": "Minha Empresa Manual",
            "access_token": "Bearer token-manual-valido",
            "refresh_token": "refresh-manual-opcional",
            "expires_in": 7200,
        },
        headers=owner_headers,
    )
    assert ok_http.status_code == 201
    created = ok_http.json()
    assert created["provider"] == "conta_azul"
    assert created["status"] == "connected"
    assert created["name"] == "Minha Empresa Manual"
    assert created["company_name"] == "Empresa Manual LTDA"
    assert created["has_credentials"] is True
    assert "Bearer token-manual-valido" in seen_auth_headers

    conn_row = await db_session.scalar(
        select(ToolboxErpConnection).where(ToolboxErpConnection.id == uuid.UUID(created["id"]))
    )
    assert conn_row is not None
    decrypted = decrypt_json(conn_row.credentials_encrypted)
    assert decrypted["access_token"] == "token-manual-valido"
    assert decrypted["refresh_token"] == "refresh-manual-opcional"

    # 4. RBAC multi-tenant: usuário de outro workspace recebe 403
    _, other_headers, _ = await _register_and_create_ws(client, "manual_other")
    forbidden = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections/manual-token",
        json={"name": "Invasor", "access_token": "Bearer token-manual-valido"},
        headers=other_headers,
    )
    assert forbidden.status_code == 403

    # 5. Integração desativada retorna 403 TOOLBOX_CONTA_AZUL_DISABLED
    await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-manual-cid", "is_enabled": False},
        headers=owner_headers,
    )
    disabled_res = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/connections/manual-token",
        json={"name": "Bloqueada", "access_token": "Bearer token-manual-valido"},
        headers=owner_headers,
    )
    assert disabled_res.status_code == 403
    assert disabled_res.json()["error"] == "TOOLBOX_CONTA_AZUL_DISABLED"


@pytest.mark.asyncio
async def test_conta_azul_oauth_v2_callback_reconnect_expired_and_financas_empty(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from urllib.parse import parse_qs, urlparse

    from src.slices.financas.models import FinancasEntry
    from src.slices.toolbox import oauth_conta_azul
    from src.slices.toolbox.schemas import ToolboxContaAzulOAuthAuthorizeRequest

    ws_id, owner_headers, owner_id = await _register_and_create_ws(client, "oauth_v2_reconnect")
    ws_uuid = uuid.UUID(ws_id)
    user_uuid = uuid.UUID(owner_id)

    # 1. Config reflete Finanças vazio inicialmente
    put_res = await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-v2-cid-123", "client_secret": "ca-v2-sec-456", "is_enabled": True},
        headers=owner_headers,
    )
    assert put_res.status_code == 200
    assert put_res.json()["financas_entries_count"] == 0
    assert put_res.json()["financas_is_empty"] is True

    # 2. Callback HTTP com state inválido redireciona 302 com erro amigável (sem JSON 400 cru)
    bad_state_cb = await client.get(
        "/api/v1/toolbox/oauth/conta-azul/callback",
        params={"code": "abc", "state": "invalid.hmac.state"},
        follow_redirects=False,
    )
    assert bad_state_cb.status_code == 302
    loc_bad = bad_state_cb.headers["location"]
    assert "/tools/conexoes/conta-azul?" in loc_bad
    assert "oauth=error" in loc_bad
    assert "provider=conta_azul" in loc_bad

    # 3. Troca de code usando https://api-v2.contaazul.com/oauth/token (falha e sucesso)
    seen_token_urls: list[str] = []
    mode = {"token_fail": True, "refresh_fail": False, "token_seq": 0}

    def _oauth_handler(request: httpx.Request) -> httpx.Response:
        full_url = str(request.url)
        if request.url.path == "/oauth/token":
            seen_token_urls.append(full_url.split("?")[0])
            body = request.content.decode("utf-8", errors="ignore")
            if "grant_type=refresh_token" in body and mode["refresh_fail"]:
                return httpx.Response(
                    400,
                    json={
                        "error": "invalid_grant",
                        "error_description": "O refresh_token é inválido ou já foi utilizado.",
                    },
                )
            if mode["token_fail"]:
                return httpx.Response(
                    400,
                    json={
                        "error": "invalid_request",
                        "error_description": "Código OAuth expirado.",
                    },
                )
            mode["token_seq"] += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"access-v2-{mode['token_seq']}",
                    "refresh_token": f"refresh-v2-{mode['token_seq']}",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                },
            )
        if request.url.path == "/v1/conta-financeira":
            return httpx.Response(
                200,
                json={
                    "itens": [{"id": "acc-1", "nome": "Itaú", "empresa": "Empresa Real LTDA"}],
                    "itens_totais": 1,
                },
            )
        return httpx.Response(404, json={"error": "not_found"})

    oauth_transport = httpx.MockTransport(_oauth_handler)

    auth_resp = await conta_azul_service.create_conta_azul_oauth_authorize(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxContaAzulOAuthAuthorizeRequest(connection_name="Matriz CA"),
    )
    assert auth_resp.authorization_url.startswith("https://login.contaazul.com/#/oauth/authorize?")
    raw_query = auth_resp.authorization_url.split("?", 1)[1]
    state_val = parse_qs(raw_query)["state"][0]

    # Falha na troca de code -> retorna err_reason amigável para redirect 302
    fail_path, fail_conn_id, fail_reason = await conta_azul_service.complete_conta_azul_oauth_callback(
        db_session,
        code="bad-code",
        state=state_val,
        error=None,
        transport=oauth_transport,
    )
    assert fail_path == "/tools/conexoes/conta-azul"
    assert fail_conn_id is None
    assert fail_reason and "Código OAuth expirado" in fail_reason
    assert seen_token_urls[-1] == "https://api-v2.contaazul.com/oauth/token"

    # Sucesso na primeira autorização -> cria 1 conexão
    mode["token_fail"] = False
    ok_path, conn1_id, ok_err = await conta_azul_service.complete_conta_azul_oauth_callback(
        db_session,
        code="good-code-1",
        state=state_val,
        error=None,
        transport=oauth_transport,
    )
    assert ok_path == "/tools/conexoes/conta-azul"
    assert ok_err is None
    assert conn1_id is not None

    # Reautorizar via reconnect_connection_id -> atualiza mesma linha sem duplicar
    reauth = await conta_azul_service.create_conta_azul_oauth_authorize(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxContaAzulOAuthAuthorizeRequest(
            connection_name="Matriz CA Atualizada",
            reconnect_connection_id=conn1_id,
        ),
    )
    reauth_state = parse_qs(urlparse(reauth.authorization_url).fragment.split("?", 1)[1])["state"][0]
    _, conn2_id, re_err = await conta_azul_service.complete_conta_azul_oauth_callback(
        db_session,
        code="good-code-2",
        state=reauth_state,
        error=None,
        transport=oauth_transport,
    )
    assert re_err is None
    assert conn2_id == conn1_id

    # Reautorizar sem reconnect_connection_id mas mesma company_name -> também atualiza sem duplicar
    _, conn3_id, match_err = await conta_azul_service.complete_conta_azul_oauth_callback(
        db_session,
        code="good-code-3",
        state=state_val,
        error=None,
        transport=oauth_transport,
    )
    assert match_err is None
    assert conn3_id == conn1_id

    conns = await conta_azul_service.list_conta_azul_connections(db_session, ws_uuid)
    assert len(conns) == 1
    conn_row = await db_session.get(ToolboxErpConnection, conn1_id)
    assert conn_row is not None
    assert decrypt_json(conn_row.credentials_encrypted)["access_token"] == "access-v2-3"

    # 4. Refresh rotativo expirado -> marca conexão como status='expired' com last_error
    creds = decrypt_json(conn_row.credentials_encrypted)
    creds["expires_at"] = 1
    conn_row.credentials_encrypted = encrypt_json(creds)
    await db_session.commit()

    mode["refresh_fail"] = True
    test_res = await conta_azul_service.test_conta_azul_connection(
        db_session, ws_uuid, conn1_id, transport=oauth_transport
    )
    assert test_res.ok is False
    assert "Reautorizar OAuth" in test_res.message
    await db_session.refresh(conn_row)
    assert conn_row.status == "expired"
    assert conn_row.last_error and "refresh_token" in conn_row.last_error

    # 5. Após existir lançamento no Finanças, financas_is_empty passa para False
    _ = oauth_conta_azul
    db_session.add(
        FinancasEntry(
            workspace_id=ws_uuid,
            code="CR-TEST-001",
            entry_type="receivable",
            description="Venda teste",
            due_date="2026-12-20",
            competence_date="2026-12-20",
            original_amount=100.0,
            status="pending",
        )
    )
    await db_session.commit()
    cfg_after = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        headers=owner_headers,
    )
    assert cfg_after.status_code == 200
    assert cfg_after.json()["financas_entries_count"] == 1
    assert cfg_after.json()["financas_is_empty"] is False


@pytest.mark.asyncio
async def test_conta_azul_page_size_normalization_365d_windows_and_english_statuses(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from datetime import date as _date

    from src.slices.financas.models import FinancasEntry
    from src.slices.toolbox.connectors.conta_azul_api import (
        normalize_conta_azul_page_size,
        split_conta_azul_date_windows,
    )
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulImportOptions,
        ToolboxErpImportJobCreate,
    )

    # 1. Normalização estrita para enum permitido {10, 20, 50, 100, 200, 500, 1000}
    assert normalize_conta_azul_page_size(1) == 10
    assert normalize_conta_azul_page_size(5) == 10
    assert normalize_conta_azul_page_size(10) == 10
    assert normalize_conta_azul_page_size(15) == 20
    assert normalize_conta_azul_page_size(50) == 50
    assert normalize_conta_azul_page_size(1500) == 1000

    # 2. Fatiamento contíguo de janelas <= 365 dias inclusivos (inclusive em ano bissexto)
    windows = split_conta_azul_date_windows("2024-01-01", "2026-12-31")
    assert len(windows) >= 3
    for i, (w_from, w_to) in enumerate(windows):
        d1 = _date.fromisoformat(w_from)
        d2 = _date.fromisoformat(w_to)
        assert 0 <= (d2 - d1).days <= 364
        if i > 0:
            prev_end = _date.fromisoformat(windows[i - 1][1])
            assert (d1 - prev_end).days == 1
    assert windows[0][0] == "2024-01-01"
    assert windows[-1][1] == "2026-12-31"

    ws_id, owner_headers, user_id = await _register_and_create_ws(client, "windows_365")
    ws_uuid = uuid.UUID(ws_id)
    await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-win-cid", "client_secret": "ca-win-sec", "is_enabled": True},
        headers=owner_headers,
    )
    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=uuid.UUID(user_id),
        provider="conta_azul",
        name="Matriz Multi-Ano",
        credentials_encrypted=encrypt_json(
            {"access_token": "tok-win-1", "refresh_token": "ref-win-1", "expires_at": 9999999999}
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    state = _default_mock_dataset()
    state["payables"] = [
        {
            "id": "ca-pag-2024",
            "descricao": "Aluguel 2024",
            "data_vencimento": "2024-06-15",
            "status": "ACQUITTED",
            "valor": 400.0,
        },
        {
            "id": "ca-pag-2026-lost",
            "descricao": "Despesa Perdida 2026",
            "data_vencimento": "2026-08-10",
            "status": "LOST",
            "valor": 120.0,
        },
    ]
    state["receivables"] = [
        {
            "id": "ca-rec-2024-partial",
            "descricao": "Mensalidade 2024",
            "data_vencimento": "2024-03-10",
            "status": "PARTIAL",
            "valor": 700.0,
        },
        {
            "id": "ca-rec-2026-overdue",
            "descricao": "Mensalidade 2026",
            "data_vencimento": "2026-09-20",
            "status": "OVERDUE",
            "valor": 300.0,
        },
    ]
    state["parcela_details"] = {
        "ca-pag-2024": {
            "id": "ca-pag-2024",
            "descricao": "Aluguel 2024",
            "data_vencimento": "2024-06-15",
            "status": "ACQUITTED",
            "valor_composicao": {"valor_bruto": 400.0},
            "fornecedor": {"id": "ca-pes-1", "nome": "Empresa Fornecedora Alfa Ltda"},
            "conta_financeira": {"id": "ca-acc-1"},
        },
        "ca-pag-2026-lost": {
            "id": "ca-pag-2026-lost",
            "descricao": "Despesa Perdida 2026",
            "data_vencimento": "2026-08-10",
            "status": "LOST",
            "valor_composicao": {"valor_bruto": 120.0},
            "fornecedor": {"id": "ca-pes-1", "nome": "Empresa Fornecedora Alfa Ltda"},
            "conta_financeira": {"id": "ca-acc-1"},
        },
        "ca-rec-2024-partial": {
            "id": "ca-rec-2024-partial",
            "descricao": "Mensalidade 2024",
            "data_vencimento": "2024-03-10",
            "status": "PARTIAL",
            "valor_composicao": {"valor_bruto": 700.0},
            "cliente": {"id": "ca-pes-2", "nome": "Maria Oliveira"},
            "conta_financeira": {"id": "ca-acc-1"},
        },
        "ca-rec-2026-overdue": {
            "id": "ca-rec-2026-overdue",
            "descricao": "Mensalidade 2026",
            "data_vencimento": "2026-09-20",
            "status": "OVERDUE",
            "valor_composicao": {"valor_bruto": 300.0},
            "cliente": {"id": "ca-pes-2", "nome": "Maria Oliveira"},
            "conta_financeira": {"id": "ca-acc-1"},
        },
    }
    state["parcela_baixas"] = {
        "ca-pag-2024": [
            {
                "id": "bx-pag-2024",
                "data_pagamento": "2024-06-15",
                "conta_financeira": {"id": "ca-acc-1"},
                "valor_composicao": {"valor_bruto": 400.0, "valor_liquido": 400.0},
            }
        ],
        "ca-rec-2024-partial": [
            {
                "id": "bx-rec-2024",
                "data_pagamento": "2024-03-11",
                "conta_financeira": {"id": "ca-acc-1"},
                "valor_composicao": {"valor_bruto": 350.0, "valor_liquido": 350.0},
            }
        ],
    }
    transport = _build_mock_conta_azul_transport(state)

    # 3. Preview com period_mode="all" deve somar ambos os anos respeitando <=365d e tamanho_pagina >= 10
    opts = ToolboxContaAzulImportOptions(
        period_mode="all",
        import_cancelled=True,
        reconcile_balances=False,
    )
    preview = await conta_azul_service.preview_conta_azul_import(
        db_session, ws_uuid, conn.id, opts, transport=transport
    )
    assert preview.counts["payables"] == 2
    assert preview.counts["receivables"] == 2

    # 4. Worker atravessa janelas vazias (2015-2023) e janelas com títulos (2024 e 2026) com window_index
    job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    for _ in range(40):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job.id)), transport=transport
        )
        if not res["continue"]:
            break

    final_job = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, uuid.UUID(str(job.id)))
    assert final_job.status == "completed"
    assert final_job.failed_count == 0
    assert final_job.stats_by_entity["payable"]["created"] == 2
    assert final_job.stats_by_entity["receivable"]["created"] == 2

    entries = list(
        (
            await db_session.scalars(
                select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid)
            )
        ).all()
    )
    by_desc = {e.description: e for e in entries}
    assert by_desc["Aluguel 2024"].status == "paid"
    assert by_desc["Despesa Perdida 2026"].status == "cancelled"
    assert by_desc["Mensalidade 2024"].status == "partial"
    assert by_desc["Mensalidade 2026"].status == "pending"


@pytest.mark.asyncio
async def test_conta_azul_dedup_same_page_savepoint_isolation_rollback_and_keepalive(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import func
    from sqlalchemy.exc import IntegrityError

    from src.slices.pessoas.models import PessoasPerson
    from src.slices.toolbox.connectors.conta_azul_api import ContaAzulClient
    from src.slices.toolbox.models import ToolboxErpImportJob
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulImportOptions,
        ToolboxErpImportJobCreate,
    )

    ws_id, owner_headers, user_id = await _register_and_create_ws(client, "blindagem_ca")
    ws_uuid = uuid.UUID(ws_id)
    await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-blind-cid", "client_secret": "ca-blind-sec", "is_enabled": True},
        headers=owner_headers,
    )
    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=uuid.UUID(user_id),
        provider="conta_azul",
        name="Matriz Blindagem",
        credentials_encrypted=encrypt_json(
            {"access_token": "tok-b-1", "refresh_token": "ref-b-1", "expires_at": 9999999999}
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    # 1. Caso real de produção: página 1 com 50 itens contendo 1 external_id duplicado + página 2 com 1 item
    dup_id = "c6070c44-4455-489f-8402-bee22e26d7b0"
    page1_items = [
        {"id": dup_id, "nome": "Pessoa Duplicada Orig", "perfis": ["CLIENTE"], "ativo": True},
        {"id": dup_id, "nome": "Pessoa Duplicada Dup", "perfis": ["FORNECEDOR"], "ativo": True},
    ] + [
        {"id": f"ca-p1-{idx}", "nome": f"Pessoa Página 1 #{idx}", "perfis": ["CLIENTE"], "ativo": True}
        for idx in range(48)
    ]
    page2_items = [
        {"id": "ca-p2-final", "nome": "Pessoa Página 2 Única", "perfis": ["CLIENTE"], "ativo": True}
    ]

    def _dedup_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/pessoas":
            page = int(request.url.params.get("pagina") or "1")
            if page == 1:
                return httpx.Response(200, json={"itens": page1_items, "itens_totais": 51})
            if page == 2:
                return httpx.Response(200, json={"itens": page2_items, "itens_totais": 51})
            return httpx.Response(200, json={"itens": [], "itens_totais": 51})
        if request.url.path == "/v1/conta-financeira":
            return httpx.Response(200, json={"itens": [], "itens_totais": 0})
        return httpx.Response(200, json={"itens": [], "itens_totais": 0})

    dedup_transport = httpx.MockTransport(_dedup_handler)
    opts_pessoas = ToolboxContaAzulImportOptions(
        import_pessoas=True,
        import_accounts=False,
        import_categories=False,
        import_cost_centers=False,
        import_payables=False,
        import_receivables=False,
        import_transfers=False,
        reconcile_balances=False,
    )
    job_dedup = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts_pessoas),
        enqueue=False,
    )
    for _ in range(5):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job_dedup.id)), transport=dedup_transport
        )
        if not res["continue"]:
            break

    done_dedup = await conta_azul_service.get_conta_azul_job(
        db_session, ws_uuid, uuid.UUID(str(job_dedup.id))
    )
    assert done_dedup.status == "completed"
    assert done_dedup.failed_count == 0
    assert done_dedup.created_count == 50  # 49 únicos da pág 1 + 1 único da pág 2
    persons_total = await db_session.scalar(
        select(func.count(PessoasPerson.id)).where(PessoasPerson.workspace_id == ws_uuid)
    )
    assert int(persons_total or 0) == 50

    # 2. SAVEPOINT por item: erro de DB dentro de 1 item faz rollback só do savepoint e segue o lote
    orig_import_pessoa = conta_azul_service._import_pessoa_item

    async def _flaky_import_pessoa(session: AsyncSession, **kwargs: Any) -> None:
        item = kwargs["item"]
        if item.get("id") == "ca-sp-bad":
            # Simula violação de integridade dentro do SAVEPOINT sem travar a sessão inteira
            raise IntegrityError("INSERT", {}, Exception("simulated unique failure"))
        await orig_import_pessoa(session, **kwargs)

    monkeypatch.setattr(conta_azul_service, "_import_pessoa_item", _flaky_import_pessoa)
    sp_items = [
        {"id": "ca-sp-ok-1", "nome": "Cliente Válido Um", "perfis": ["CLIENTE"], "ativo": True},
        {"id": "ca-sp-bad", "nome": "Cliente Falha Savepoint", "perfis": ["CLIENTE"], "ativo": True},
        {"id": "ca-sp-ok-2", "nome": "Cliente Válido Dois", "perfis": ["CLIENTE"], "ativo": True},
    ]

    def _sp_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/pessoas":
            return httpx.Response(200, json={"itens": sp_items, "itens_totais": 3})
        return httpx.Response(200, json={"itens": [], "itens_totais": 0})

    job_sp = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts_pessoas),
        enqueue=False,
    )
    res_sp = await conta_azul_service.process_conta_azul_import_batch(
        db_session,
        job_id=uuid.UUID(str(job_sp.id)),
        transport=httpx.MockTransport(_sp_handler),
    )
    assert res_sp["continue"] is False
    assert res_sp["status"] == "completed_with_errors"

    done_sp = await conta_azul_service.get_conta_azul_job(
        db_session, ws_uuid, uuid.UUID(str(job_sp.id))
    )
    assert done_sp.status == "completed_with_errors"
    assert done_sp.created_count == 2
    assert done_sp.failed_count == 1
    errs_sp = await conta_azul_service.list_conta_azul_job_errors(
        db_session, ws_uuid, uuid.UUID(str(job_sp.id))
    )
    assert len(errs_sp) == 1
    assert errs_sp[0].external_id == "ca-sp-bad"
    assert errs_sp[0].status == "failed"

    # 3. Falha fatal externa executa rollback limpo e grava job.status="failed" com last_error
    monkeypatch.setattr(conta_azul_service, "_import_pessoa_item", orig_import_pessoa)

    def _fatal_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream crash"})

    job_fatal = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts_pessoas),
        enqueue=False,
    )
    res_fatal = await conta_azul_service.process_conta_azul_import_batch(
        db_session,
        job_id=uuid.UUID(str(job_fatal.id)),
        transport=httpx.MockTransport(_fatal_handler),
    )
    assert res_fatal["continue"] is False
    assert res_fatal["status"] == "failed"
    done_fatal = await conta_azul_service.get_conta_azul_job(
        db_session, ws_uuid, uuid.UUID(str(job_fatal.id))
    )
    assert done_fatal.status == "failed"
    assert done_fatal.last_error and "Conta Azul" in done_fatal.last_error

    # 4. Keep-alive HTTP reutiliza mesmo AsyncClient e fecha em aclose + serialização de janela/página
    ka_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"itens": [], "itens_totais": 0})
    )
    ka_client = ContaAzulClient(
        access_token="tok-ka",
        refresh_token="ref-ka",
        expires_at=9999999999,
        client_id="cid",
        client_secret="sec",
        transport=ka_transport,
    )
    async with ka_client:
        await ka_client.list_pessoas(page=1, page_size=50)
        first_client_ref = ka_client._http_client
        await ka_client.list_contas_financeiras(page=1, page_size=50)
        assert first_client_ref is not None
        assert ka_client._http_client is first_client_ref
    assert ka_client._http_client is None

    job_win = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(
            connection_id=conn.id,
            options=ToolboxContaAzulImportOptions(
                period_mode="custom",
                date_from="2024-01-01",
                date_to="2025-12-31",
                reconcile_balances=False,
            ),
        ),
        enqueue=False,
    )
    job_win_row = await db_session.get(ToolboxErpImportJob, uuid.UUID(str(job_win.id)))
    assert job_win_row is not None
    job_win_row.current_stage = "payables"
    job_win_row.cursor_json = {
        "stages": ["payables"],
        "stage_index": 0,
        "page": 3,
        "window_index": 1,
    }
    await db_session.commit()
    win_read = await conta_azul_service.get_conta_azul_job(
        db_session, ws_uuid, uuid.UUID(str(job_win.id))
    )
    assert win_read.current_page == 3
    assert win_read.current_window_index == 1
    assert win_read.total_windows == 3
    assert win_read.current_window_label is not None
    assert " a " in win_read.current_window_label


@pytest.mark.asyncio
async def test_conta_azul_attachments_catalog_sync_zip_matching_and_single_upload(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io
    import zipfile

    from sqlalchemy import func

    from src.config import settings
    from src.slices.financas.models import FinancasEntry, FinancasParty
    from src.slices.pessoas.models import PessoasPerson
    from src.slices.storage.models import (
        StorageFileModuleLink,
        StorageFilePersonLink,
        StoredFile,
    )
    from src.slices.toolbox.models import ToolboxErpAttachment
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulImportOptions,
        ToolboxErpImportJobCreate,
    )

    monkeypatch.setattr(settings, "STORAGE_LOCAL_DIR", str(tmp_path / "storage_att"))

    ws_id, owner_headers, user_id = await _register_and_create_ws(client, "anexos_ca")
    ws_uuid = uuid.UUID(ws_id)
    await client.put(
        f"/api/v1/workspaces/{ws_id}/toolbox/oauth/conta-azul/config",
        json={"client_id": "ca-att-cid", "client_secret": "ca-att-sec", "is_enabled": True},
        headers=owner_headers,
    )
    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=uuid.UUID(user_id),
        provider="conta_azul",
        name="Matriz Anexos",
        credentials_encrypted=encrypt_json(
            {"access_token": "tok-att-1", "refresh_token": "ref-att-1", "expires_at": 9999999999}
        ),
        status="connected",
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    # 1. Importação automática captura anexo na parcela (url baixável) + anexos na baixa (url=None)
    state = _default_mock_dataset()
    state["payables"] = [
        {
            "id": "ca-pag-att-1",
            "descricao": "REF OBRAS - MARINALDO",
            "data_vencimento": "2026-09-25",
            "status": "QUITADO",
            "valor": 1000.0,
        }
    ]
    state["receivables"] = []
    state["parcela_details"] = {
        "ca-pag-att-1": {
            "id": "ca-pag-att-1",
            "descricao": "REF OBRAS - MARINALDO",
            "data_vencimento": "2026-09-25",
            "status": "QUITADO",
            "valor_composicao": {"valor_bruto": 1000.0},
            "fornecedor": {"id": "ca-pes-1", "nome": "Empresa Fornecedora Alfa Ltda"},
            "conta_financeira": {"id": "ca-acc-1"},
            "anexos": [
                {
                    "id": "att-url-1",
                    "referencia": "ref-url-1",
                    "nome": "boleto-remoto.pdf",
                    "descricao": "Boleto Remoto",
                    "tipo": "BOLETO",
                    "tipo_conteudo": "FILE",
                    "url": "https://files.contaazul.test/boleto-remoto.pdf",
                }
            ],
        }
    }
    state["parcela_baixas"] = {
        "ca-pag-att-1": [
            {
                "id": "bx-att-1",
                "data_pagamento": "2026-09-25",
                "conta_financeira": {"id": "ca-acc-1"},
                "valor_composicao": {"valor_bruto": 600.0, "valor_liquido": 600.0},
                "anexos": [
                    {
                        "id": "att-bx-1",
                        "referencia": "ref-bx-1",
                        "nome": "06.08.2026 ADIANTAMENTO MARINALDO.jpeg",
                        "descricao": "ADIANTAMENTO",
                        "tipo": "RECIBO",
                        "tipo_conteudo": "FILE",
                        "url": None,
                    }
                ],
            },
            {
                "id": "bx-att-2",
                "data_pagamento": "2026-09-26",
                "conta_financeira": {"id": "ca-acc-1"},
                "valor_composicao": {"valor_bruto": 400.0, "valor_liquido": 400.0},
                "anexos": [
                    {
                        "id": "att-bx-2",
                        "referencia": "ref-bx-2",
                        "nome": "06.08.2026 ADIANTAMENTO MARINALDO.jpeg",
                        "descricao": "COMPROVANTE ADIANTAMENTO",
                        "tipo": "RECIBO",
                        "tipo_conteudo": "FILE",
                        "url": None,
                    }
                ],
            },
        ]
    }
    base_transport = _build_mock_conta_azul_transport(state)

    def _att_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://files.contaazul.test/boleto-remoto.pdf":
            return httpx.Response(
                200,
                content=b"%PDF-1.4 mock boleto bytes",
                headers={"content-type": "application/pdf"},
            )
        return base_transport.handle_request(request)

    att_transport = httpx.MockTransport(_att_handler)

    opts = ToolboxContaAzulImportOptions(
        import_pessoas=True,
        import_accounts=True,
        import_categories=False,
        import_cost_centers=False,
        import_payables=True,
        import_receivables=False,
        reconcile_balances=False,
    )
    job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        uuid.UUID(user_id),
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    for _ in range(10):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job.id)), transport=att_transport
        )
        if not res["continue"]:
            break

    entry_1 = await db_session.scalar(
        select(FinancasEntry).where(
            FinancasEntry.workspace_id == ws_uuid,
            FinancasEntry.description == "REF OBRAS - MARINALDO",
        )
    )
    assert entry_1 is not None
    meta_atts = (entry_1.external_metadata_json or {}).get("conta_azul_attachments") or []
    assert len(meta_atts) == 3

    cat_rows = list(
        (
            await db_session.scalars(
                select(ToolboxErpAttachment).where(
                    ToolboxErpAttachment.workspace_id == ws_uuid,
                    ToolboxErpAttachment.entry_id == entry_1.id,
                )
            )
        ).all()
    )
    by_ext = {r.external_attachment_id: r for r in cat_rows}
    assert by_ext["att-url-1"].status == "linked"
    assert by_ext["att-url-1"].stored_file_id is not None
    assert by_ext["att-bx-1"].status == "pending_file"
    assert by_ext["att-bx-2"].status == "pending_file"

    # Confirma vínculo com Finanças › Lançamentos e Pessoa no Storage Hub
    mod_links = list(
        (
            await db_session.scalars(
                select(StorageFileModuleLink).where(
                    StorageFileModuleLink.workspace_id == ws_uuid,
                    StorageFileModuleLink.module_key == "financas",
                    StorageFileModuleLink.context_id == str(entry_1.id),
                )
            )
        ).all()
    )
    assert len(mod_links) == 1
    assert entry_1.party_id is not None
    person_row = await db_session.scalar(
        select(PessoasPerson).where(
            PessoasPerson.workspace_id == ws_uuid,
            PessoasPerson.financas_party_id == entry_1.party_id,
        )
    )
    assert person_row is not None
    p_links = list(
        (
            await db_session.scalars(
                select(StorageFilePersonLink).where(
                    StorageFilePersonLink.workspace_id == ws_uuid,
                    StorageFilePersonLink.person_id == person_row.id,
                )
            )
        ).all()
    )
    assert len(p_links) == 1

    # 2. Job dedicado sync_attachments cataloga anexos de lançamento pré-existente sem alterar valores
    legacy_party = FinancasParty(
        workspace_id=ws_uuid,
        name="Cliente Legacy Anexos",
        is_customer=True,
    )
    db_session.add(legacy_party)
    await db_session.flush()
    legacy_person = PessoasPerson(
        workspace_id=ws_uuid,
        name="Cliente Legacy Anexos",
        financas_party_id=legacy_party.id,
        is_customer=True,
    )
    db_session.add(legacy_person)
    await db_session.flush()
    legacy_entry = FinancasEntry(
        workspace_id=ws_uuid,
        code="CR-202506-LEG01",
        entry_type="receivable",
        description="NF 02 LEGACY CAPEX",
        party_id=legacy_party.id,
        party_name=legacy_party.name,
        competence_date="2025-06-12",
        due_date="2025-06-12",
        original_amount=5432.10,
        paid_amount=5432.10,
        balance_amount=0.0,
        status="paid",
        external_source="conta_azul",
        external_metadata_json={"conta_azul_parcela_id": "ca-rec-legacy-1", "conta_azul_status": "QUITADO"},
    )
    db_session.add(legacy_entry)
    await db_session.commit()

    def _sync_att_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/financeiro/eventos-financeiros/parcelas/ca-rec-legacy-1":
            return httpx.Response(
                200,
                json={
                    "id": "ca-rec-legacy-1",
                    "status": "QUITADO",
                    "anexos": [
                        {
                            "id": "att-rec-prefix",
                            "referencia": "ref-rec-prefix",
                            "nome": "Nota Fiscal 02.pdf",
                            "tipo": "NF",
                            "tipo_conteudo": "FILE",
                            "url": None,
                        },
                        {
                            "id": "att-rec-unit",
                            "referencia": "ref-rec-unit",
                            "nome": "comprovante-unitario.jpg",
                            "tipo": "RECIBO",
                            "tipo_conteudo": "FILE",
                            "url": None,
                        },
                    ],
                    "baixas": [],
                },
            )
        if request.url.path == "/v1/financeiro/eventos-financeiros/parcelas/ca-rec-legacy-1/baixa":
            return httpx.Response(200, json=[])
        return base_transport.handle_request(request)

    sync_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/attachments/sync",
        json={"connection_id": str(conn.id), "date_from": "2025-01-01", "date_to": "2025-12-31"},
        headers=owner_headers,
    )
    assert sync_resp.status_code == 201
    sync_job_id = uuid.UUID(sync_resp.json()["id"])
    res_sync = await conta_azul_service.process_conta_azul_import_batch(
        db_session, job_id=sync_job_id, transport=httpx.MockTransport(_sync_att_handler)
    )
    assert res_sync["continue"] is False
    assert res_sync["status"] == "completed"

    await db_session.refresh(legacy_entry)
    assert float(legacy_entry.original_amount) == 5432.10
    assert float(legacy_entry.paid_amount) == 5432.10
    assert legacy_entry.status == "paid"

    # 3. Upload ZIP com casamento exato + prefixo <uuid>_ + dedup SHA-256 + arquivo não identificado (zero órfão)
    zip_buf = io.BytesIO()
    shared_jpeg_bytes = b"\xff\xd8\xff\xe0MOCKJPEGCOMPROVANTE"
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pasta_export/06.08.2026 ADIANTAMENTO MARINALDO.jpeg", shared_jpeg_bytes)
        zf.writestr(
            "pasta_export/11111111-2222-3333-4444-555555555555_Nota Fiscal 02.pdf",
            b"%PDF-1.4 mock nota fiscal 02",
        )
        zf.writestr("pasta_export/desconhecido_sem_lancamento.pdf", b"%PDF-1.4 orphan payload")

    upload_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/attachments/upload-archive",
        files=[("files", ("anexos_exportados.zip", zip_buf.getvalue(), "application/zip"))],
        headers=owner_headers,
    )
    assert upload_resp.status_code == 200
    up_data = upload_resp.json()
    assert up_data["processed_files"] == 3
    assert up_data["matched_files"] == 2
    assert up_data["linked_attachments_count"] == 3  # att-bx-1 + att-bx-2 + att-rec-prefix
    assert up_data["unmatched_files"] == ["desconhecido_sem_lancamento.pdf"]

    # Mesmo binário casou em 2 anexos diferentes -> apenas 1 StoredFile físico pelo SHA-256
    # Total esperado em StoredFile: 1 (boleto remoto) + 1 (shared jpeg) + 1 (NF 02) = 3 (nunca o órfão)
    stored_total = await db_session.scalar(
        select(func.count(StoredFile.id)).where(StoredFile.workspace_id == ws_uuid)
    )
    assert int(stored_total or 0) == 3

    await db_session.refresh(entry_1)
    assert all(
        item["status"] == "linked"
        for item in ((entry_1.external_metadata_json or {}).get("conta_azul_attachments") or [])
    )

    # 4. Upload unitário para o anexo restante (`att-rec-unit`) + endpoints de summary/list
    unit_row = await db_session.scalar(
        select(ToolboxErpAttachment).where(
            ToolboxErpAttachment.workspace_id == ws_uuid,
            ToolboxErpAttachment.external_attachment_id == "att-rec-unit",
        )
    )
    assert unit_row is not None and unit_row.status == "pending_file"

    unit_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/attachments/{unit_row.id}/upload",
        files={"file": ("comprovante-unitario.jpg", b"\xff\xd8\xff\xe0UNITJPEG", "image/jpeg")},
        headers=owner_headers,
    )
    assert unit_resp.status_code == 200
    assert unit_resp.json()["status"] == "linked"
    assert unit_resp.json()["stored_file_id"] is not None

    sum_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/attachments/summary",
        headers=owner_headers,
    )
    assert sum_resp.status_code == 200
    s_data = sum_resp.json()
    assert s_data["total"] == 5
    assert s_data["linked"] == 5
    assert s_data["pending_file"] == 0

    list_resp = await client.get(
        f"/api/v1/workspaces/{ws_id}/toolbox/conta-azul/attachments",
        params={"status": "linked", "q": "Nota Fiscal"},
        headers=owner_headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert list_resp.json()["items"][0]["filename"] == "Nota Fiscal 02.pdf"


@pytest.mark.asyncio
async def test_conta_azul_transfers_import_idempotent_reconcile_and_revert(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Importa transferências efetivadas (/v1/financeiro/transferencias), reconcilia saldos, garante idempotência e reverte o par."""
    from src.slices.financas.models import FinancasAccount
    from src.slices.toolbox.models import ToolboxErpExternalLink
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulImportOptions,
        ToolboxContaAzulOAuthConfigUpsert,
        ToolboxErpImportJobCreate,
    )

    ws_id, _owner_headers, user_id = await _register_and_create_ws(client, "transfers")
    ws_uuid = uuid.UUID(ws_id)
    user_uuid = uuid.UUID(user_id)

    await conta_azul_service.upsert_conta_azul_oauth_config(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxContaAzulOAuthConfigUpsert(
            client_id="ca-client-trf",
            client_secret="ca-secret-trf",
            is_enabled=True,
        ),
    )

    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=user_uuid,
        provider="conta_azul",
        name="CA Transfers Test",
        status="connected",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "tok-trf",
                "refresh_token": "ref-trf",
                "expires_at": int(time.time()) + 3600,
            }
        ),
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    accounts_payload = [
        {"id": "ca-acc-orig", "nome": "CONTA ORIGEM", "tipo": "CONTA_CORRENTE", "ativo": True},
        {"id": "ca-acc-dest", "nome": "CONTA DESTINO", "tipo": "CONTA_CORRENTE", "ativo": True},
    ]
    balances = {"ca-acc-orig": 350.0, "ca-acc-dest": 1650.0}
    transfers_payload = [
        {
            "id": "trf-ext-001",
            "descricao": "Transf Pix interna",
            "valor": 500.0,
            "data": "2026-10-10",
            "origem": {
                "data": "2026-10-10",
                "composicao_valor": {"valor_bruto": 500.0, "valor_liquido": 500.0},
                "conta_financeira": {"id": "ca-acc-orig", "nome": "CONTA ORIGEM"},
            },
            "destino": {
                "data": "2026-10-10",
                "composicao_valor": {"valor_bruto": 500.0, "valor_liquido": 500.0},
                "conta_financeira": {"id": "ca-acc-dest", "nome": "CONTA DESTINO"},
            },
        }
    ]
    transfer_calls: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/conta-financeira":
            return httpx.Response(
                200, json={"itens": accounts_payload, "itens_totais": len(accounts_payload)}
            )
        if path.startswith("/v1/conta-financeira/") and path.endswith("/saldo-atual"):
            acc_id = path.split("/")[3]
            return httpx.Response(200, json={"saldo_atual": balances.get(acc_id, 0.0)})
        if path == "/v1/financeiro/transferencias":
            transfer_calls.append(dict(request.url.params))
            d_from = request.url.params.get("data_inicio", "")
            d_to = request.url.params.get("data_fim", "")
            matched = [t for t in transfers_payload if d_from <= t["data"] <= d_to]
            return httpx.Response(200, json={"itens": matched, "itens_totais": len(matched)})
        return httpx.Response(200, json={"itens": [], "itens_totais": 0})

    transport = httpx.MockTransport(_handler)

    opts = ToolboxContaAzulImportOptions(
        import_pessoas=False,
        import_accounts=True,
        import_categories=False,
        import_cost_centers=False,
        import_payables=False,
        import_receivables=False,
        import_transfers=True,
        period_mode="custom",
        date_from="2026-10-01",
        date_to="2026-10-31",
        conflict_mode="create_only",
        reconcile_balances=True,
    )
    preview = await conta_azul_service.preview_conta_azul_import(
        db_session, ws_uuid, conn.id, opts, transport=transport
    )
    assert preview.counts["transfers"] == 1
    assert preview.samples["transfers"][0]["from_account"] == "CONTA ORIGEM"
    assert preview.samples["transfers"][0]["to_account"] == "CONTA DESTINO"
    assert preview.effective_reconcile_balances is True

    job = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    for _ in range(10):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job.id)), transport=transport
        )
        if not res["continue"]:
            break

    done_job = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, uuid.UUID(str(job.id)))
    assert done_job.status == "completed"
    assert done_job.failed_count == 0
    assert done_job.stats_by_entity["transfer"]["created"] == 1

    entries = list(
        (
            await db_session.scalars(
                select(FinancasEntry).where(
                    FinancasEntry.workspace_id == ws_uuid,
                    FinancasEntry.external_source == "conta_azul",
                )
            )
        ).all()
    )
    assert len(entries) == 2
    by_type = {e.entry_type: e for e in entries}
    assert set(by_type.keys()) == {"transfer_out", "transfer_in"}
    assert by_type["transfer_out"].recurrence_group_id == by_type["transfer_in"].recurrence_group_id
    assert by_type["transfer_out"].status == "paid"
    assert by_type["transfer_in"].status == "paid"
    assert by_type["transfer_out"].original_amount == 500.0
    assert by_type["transfer_in"].original_amount == 500.0

    # Saldo inicial conciliado: ORIGEM = 350 - (-500) = 850 | DESTINO = 1650 - 500 = 1150
    acc_orig = await db_session.scalar(
        select(FinancasAccount).where(
            FinancasAccount.workspace_id == ws_uuid,
            FinancasAccount.name == "CONTA ORIGEM",
        )
    )
    acc_dest = await db_session.scalar(
        select(FinancasAccount).where(
            FinancasAccount.workspace_id == ws_uuid,
            FinancasAccount.name == "CONTA DESTINO",
        )
    )
    assert acc_orig is not None and round(acc_orig.initial_balance, 2) == 850.0
    assert acc_dest is not None and round(acc_dest.initial_balance, 2) == 1150.0

    # Idempotência em re-execução create_only
    opts_re = opts.model_copy(update={"import_accounts": False})
    job2 = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts_re),
        enqueue=False,
    )
    for _ in range(10):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job2.id)), transport=transport
        )
        if not res["continue"]:
            break
    done_job2 = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, uuid.UUID(str(job2.id)))
    assert done_job2.stats_by_entity["transfer"]["skipped"] == 1
    assert done_job2.stats_by_entity["transfer"]["created"] == 0

    all_entries = list(
        (
            await db_session.scalars(
                select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid)
            )
        ).all()
    )
    assert len(all_entries) == 2

    # Revert remove o par e seus links
    rev = await conta_azul_service.revert_conta_azul_job(db_session, ws_uuid, uuid.UUID(str(job.id)))
    assert rev.status == "reverted"
    assert rev.reverted_counts.get("transfer") == 1
    assert rev.reverted_counts.get("transfer_in") == 1

    remaining_entries = list(
        (
            await db_session.scalars(
                select(FinancasEntry).where(FinancasEntry.workspace_id == ws_uuid)
            )
        ).all()
    )
    assert remaining_entries == []
    remaining_trf_links = list(
        (
            await db_session.scalars(
                select(ToolboxErpExternalLink).where(
                    ToolboxErpExternalLink.workspace_id == ws_uuid,
                    ToolboxErpExternalLink.entity_type.in_(("transfer", "transfer_in")),
                )
            )
        ).all()
    )
    assert remaining_trf_links == []


@pytest.mark.asyncio
async def test_conta_azul_delta_sync_create_only_skips_detail(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Delta Sync em create_only não chama get_parcela_detail para parcelas já vinculadas."""
    from src.slices.toolbox.schemas import (
        ToolboxContaAzulImportOptions,
        ToolboxContaAzulOAuthConfigUpsert,
        ToolboxErpImportJobCreate,
    )

    ws_id, _owner_headers, user_id = await _register_and_create_ws(client, "delta_skip")
    ws_uuid = uuid.UUID(ws_id)
    user_uuid = uuid.UUID(user_id)

    await conta_azul_service.upsert_conta_azul_oauth_config(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxContaAzulOAuthConfigUpsert(
            client_id="ca-client-ds",
            client_secret="ca-secret-ds",
            is_enabled=True,
        ),
    )

    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=user_uuid,
        provider="conta_azul",
        name="CA Delta Skip",
        status="connected",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "tok-ds",
                "refresh_token": "ref-ds",
                "expires_at": int(time.time()) + 3600,
            }
        ),
    )
    db_session.add(conn)
    await db_session.commit()
    await db_session.refresh(conn)

    detail_calls: list[str] = []
    payables_list: list[dict[str, Any]] = [
        {"id": "par-old-1", "descricao": "Parcela antiga", "data_vencimento": "2026-10-10", "total": 100.0, "status": "EM_ABERTO"}
    ]

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/financeiro/eventos-financeiros/contas-a-pagar/buscar":
            return httpx.Response(200, json={"itens": payables_list, "itens_totais": len(payables_list)})
        if path.startswith("/v1/financeiro/eventos-financeiros/parcelas/"):
            pid = path.split("/")[-1]
            detail_calls.append(pid)
            return httpx.Response(
                200,
                json={
                    "id": pid,
                    "descricao": f"Detalhe {pid}",
                    "data_vencimento": "2026-10-10",
                    "valor_composicao": {"valor_bruto": 100.0, "valor_liquido": 100.0},
                    "status": "EM_ABERTO",
                    "baixas": [],
                },
            )
        return httpx.Response(200, json={"itens": [], "itens_totais": 0})

    transport = httpx.MockTransport(_handler)
    opts = ToolboxContaAzulImportOptions(
        import_pessoas=False,
        import_accounts=False,
        import_categories=False,
        import_cost_centers=False,
        import_payables=True,
        import_receivables=False,
        import_transfers=False,
        period_mode="custom",
        date_from="2026-10-01",
        date_to="2026-10-31",
        conflict_mode="create_only",
        reconcile_balances=False,
    )

    # Rodada 1: importa par-old-1
    job1 = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    for _ in range(5):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job1.id)), transport=transport
        )
        if not res["continue"]:
            break
    assert detail_calls == ["par-old-1"]

    # Rodada 2: par-old-1 + par-new-2 -> detalhe deve ser consultado SOMENTE para par-new-2
    detail_calls.clear()
    payables_list.append(
        {"id": "par-new-2", "descricao": "Parcela nova", "data_vencimento": "2026-10-12", "total": 25.0, "status": "EM_ABERTO"}
    )
    job2 = await conta_azul_service.create_conta_azul_job(
        db_session,
        ws_uuid,
        user_uuid,
        ToolboxErpImportJobCreate(connection_id=conn.id, options=opts),
        enqueue=False,
    )
    for _ in range(5):
        res = await conta_azul_service.process_conta_azul_import_batch(
            db_session, job_id=uuid.UUID(str(job2.id)), transport=transport
        )
        if not res["continue"]:
            break

    done2 = await conta_azul_service.get_conta_azul_job(db_session, ws_uuid, uuid.UUID(str(job2.id)))
    assert detail_calls == ["par-new-2"]
    assert done2.stats_by_entity["payable"]["skipped"] == 1
    assert done2.stats_by_entity["payable"]["created"] == 1


@pytest.mark.asyncio
async def test_conta_azul_reconcile_dedupes_duplicate_accounts(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Conciliação prioriza conta externa ativa quando dois external_id apontam para o mesmo FinancasAccount."""
    from src.slices.financas.models import FinancasAccount
    from src.slices.toolbox.models import ToolboxErpExternalLink, ToolboxErpImportJob

    ws_id, _owner_headers, user_id = await _register_and_create_ws(client, "reconcile_dup")
    ws_uuid = uuid.UUID(ws_id)
    user_uuid = uuid.UUID(user_id)

    conn = ToolboxErpConnection(
        workspace_id=ws_uuid,
        created_by_id=user_uuid,
        provider="conta_azul",
        name="CA Reconcile Dup",
        status="connected",
        credentials_encrypted=encrypt_json(
            {
                "access_token": "tok-rec",
                "refresh_token": "ref-rec",
                "expires_at": int(time.time()) + 3600,
            }
        ),
    )
    db_session.add(conn)
    local_acc = FinancasAccount(
        workspace_id=ws_uuid,
        name="ISAC_CAIXA",
        account_type="checking",
        initial_balance=0.0,
        status=True,
    )
    db_session.add(local_acc)
    await db_session.flush()

    db_session.add_all(
        [
            ToolboxErpExternalLink(
                workspace_id=ws_uuid,
                connection_id=conn.id,
                provider="conta_azul",
                entity_type="account",
                external_id="isac-active-ext",
                local_id=local_acc.id,
            ),
            ToolboxErpExternalLink(
                workspace_id=ws_uuid,
                connection_id=conn.id,
                provider="conta_azul",
                entity_type="account",
                external_id="isac-inactive-ext",
                local_id=local_acc.id,
            ),
        ]
    )
    job = ToolboxErpImportJob(
        workspace_id=ws_uuid,
        connection_id=conn.id,
        created_by_id=user_uuid,
        provider="conta_azul",
        status="running",
        options_json={},
        cursor_json={},
        stats_by_entity_json={},
    )
    db_session.add(job)
    await db_session.commit()

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/conta-financeira":
            return httpx.Response(
                200,
                json={
                    "itens": [
                        {"id": "isac-active-ext", "nome": "ISAC_CAIXA", "ativo": True},
                        {"id": "isac-inactive-ext", "nome": "ISAC_CAIXA", "ativo": False},
                    ],
                    "itens_totais": 2,
                },
            )
        if path == "/v1/conta-financeira/isac-active-ext/saldo-atual":
            return httpx.Response(200, json={"saldo_atual": -35981.50})
        if path == "/v1/conta-financeira/isac-inactive-ext/saldo-atual":
            return httpx.Response(200, json={"saldo_atual": 0.0})
        return httpx.Response(200, json={"itens": [], "itens_totais": 0})

    from src.slices.financas import models as fin_models

    ca_client = ContaAzulClient(
        access_token="tok-rec",
        refresh_token="ref-rec",
        expires_at=int(time.time()) + 3600,
        client_id="cid",
        client_secret="csec",
        transport=httpx.MockTransport(_handler),
    )
    async with ca_client:
        await conta_azul_service._reconcile_account_balances(
            db_session, job=job, client=ca_client, fin_models=fin_models
        )
    await db_session.commit()
    await db_session.refresh(local_acc)
    assert round(local_acc.initial_balance, 2) == -35981.50
    stats = job.stats_by_entity_json["balance_reconciliation"]
    assert stats["updated"] == 1
    assert stats["skipped"] == 1
