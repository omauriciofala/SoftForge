import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"brasilapi_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "BrasilAPI Tester"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace BrasilAPI"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_brasilapi_slice_endpoints_and_contact_enrichment(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Status & Catálogo
    status_resp = await client.get("/api/v1/brasilapi/status", headers=headers)
    assert status_resp.status_code == 200
    assert len(status_resp.json()["services"]) >= 6

    # 2. DDD Lookup
    ddd_resp = await client.get("/api/v1/brasilapi/ddd/11", headers=headers)
    assert ddd_resp.status_code == 200
    assert ddd_resp.json()["state"] == "SP"

    # 3. Feriados Lookup
    fer_resp = await client.get("/api/v1/brasilapi/feriados/2026", headers=headers)
    assert fer_resp.status_code == 200
    assert len(fer_resp.json()) >= 8

    # 4. Bancos & IBGE UFs
    banks_resp = await client.get("/api/v1/brasilapi/banks?q=brasil", headers=headers)
    assert banks_resp.status_code == 200

    uf_resp = await client.get("/api/v1/brasilapi/ibge/uf", headers=headers)
    assert uf_resp.status_code == 200
    assert len(uf_resp.json()) == 27

    # 5. Enriquecimento automático de DDD -> UF na criação e via endpoint enrich-brasilapi
    contact_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        json={
            "name": "Contato Minas",
            "wa_identity": "5531999998888@s.whatsapp.net",
            "phone": "5531999998888",
            "channel": "whatsapp",
        },
        headers=headers,
    )
    assert contact_resp.status_code == 201
    contact_id = contact_resp.json()["id"]

    enrich_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}/enrich-brasilapi",
        json={"auto_ddd": True},
        headers=headers,
    )
    assert enrich_resp.status_code == 200
    assert enrich_resp.json()["ficha"]["uf"] == "MG"
    assert enrich_resp.json()["ficha"]["ddd"] == "31"


@pytest.mark.asyncio
async def test_brasilapi_fipe_endpoints_and_cache(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.slices.brasilapi import service as brasilapi_service

    _, headers = await _setup_workspace(client)
    brasilapi_service._CACHE.clear()
    calls: list[str] = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: object) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> object:
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            _ = args, kwargs

        async def __aenter__(self) -> "_FakeAsyncClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            _ = args

        async def get(self, url: str) -> _FakeResp:
            calls.append(url)
            if url.endswith("/fipe/marcas/v1/carros"):
                return _FakeResp(200, [{"nome": "Volkswagen", "valor": "59"}])
            if url.endswith("/fipe/veiculos/v1/carros/59"):
                return _FakeResp(200, [{"modelo": "Golf Highline 1.4 TSI"}])
            if url.endswith("/fipe/preco/v1/005340-6"):
                return _FakeResp(
                    200,
                    [
                        {
                            "valor": "R$ 85.420,00",
                            "marca": "VW - VolksWagen",
                            "modelo": "Golf Highline 1.4 TSI 16V Aut.",
                            "anoModelo": 2016,
                            "combustivel": "Gasolina",
                            "codigoFipe": "005340-6",
                            "mesReferencia": "dezembro de 2026",
                            "tipoVeiculo": 1,
                            "siglaCombustivel": "G",
                        }
                    ],
                )
            return _FakeResp(404, {"message": "Not found"})

    monkeypatch.setattr(brasilapi_service.httpx, "AsyncClient", _FakeAsyncClient)

    brands_resp = await client.get("/api/v1/brasilapi/fipe/marcas/carros", headers=headers)
    assert brands_resp.status_code == 200
    assert brands_resp.json() == [{"nome": "Volkswagen", "valor": "59"}]

    models_resp = await client.get("/api/v1/brasilapi/fipe/veiculos/carros/59", headers=headers)
    assert models_resp.status_code == 200
    assert models_resp.json() == [{"modelo": "Golf Highline 1.4 TSI"}]

    price_resp = await client.get("/api/v1/brasilapi/fipe/preco/005340-6", headers=headers)
    assert price_resp.status_code == 200
    assert price_resp.json()[0]["price_cents"] == 8542000
    assert price_resp.json()[0]["ano_modelo"] == 2016

    # Segunda chamada deve atingir o cache sem disparar httpx
    price_cached = await client.get("/api/v1/brasilapi/fipe/preco/005340-6", headers=headers)
    assert price_cached.status_code == 200
    assert len(calls) == 3

    invalid_type = await client.get("/api/v1/brasilapi/fipe/marcas/barcos", headers=headers)
    assert invalid_type.status_code == 400
