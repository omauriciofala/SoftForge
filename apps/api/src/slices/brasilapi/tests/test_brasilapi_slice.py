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
                return _FakeResp(200, [{"modelo": "Golf Highline 1.4 TSI", "valor": "7530"}])
            if url.endswith("/fipe/anos/v1/carros/59/7530"):
                return _FakeResp(200, [{"nome": "2016 Gasolina", "valor": "2016-1"}])
            if url.endswith("/fipe/detalhes/v1/carros/59/7530/2016-1"):
                return _FakeResp(
                    200,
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
                    },
                )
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
            if "tabela_referencia=315" in url and "/fipe/marcas/v1/carros" in url:
                return _FakeResp(200, [{"nome": "Fiat", "valor": "21"}])
            return _FakeResp(404, {"message": "Not found"})

    monkeypatch.setattr(brasilapi_service.httpx, "AsyncClient", _FakeAsyncClient)

    brands_resp = await client.get("/api/v1/brasilapi/fipe/marcas/carros", headers=headers)
    assert brands_resp.status_code == 200
    assert brands_resp.json() == [{"nome": "Volkswagen", "valor": "59"}]

    models_resp = await client.get("/api/v1/brasilapi/fipe/veiculos/carros/59", headers=headers)
    assert models_resp.status_code == 200
    assert models_resp.json() == [{"modelo": "Golf Highline 1.4 TSI", "valor": "7530"}]

    years_resp = await client.get("/api/v1/brasilapi/fipe/anos/carros/59/7530", headers=headers)
    assert years_resp.status_code == 200
    assert years_resp.json() == [{"nome": "2016 Gasolina", "valor": "2016-1"}]

    detail_resp = await client.get(
        "/api/v1/brasilapi/fipe/detalhes/carros/59/7530/2016-1", headers=headers
    )
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()
    assert detail_data["codigo_fipe"] == "005340-6"
    assert detail_data["price_cents"] == 8542000
    assert detail_data["source"] == "brasilapi"
    assert detail_data["cached"] is False

    price_resp = await client.get("/api/v1/brasilapi/fipe/preco/005340-6", headers=headers)
    assert price_resp.status_code == 200
    assert price_resp.json()[0]["price_cents"] == 8542000
    assert price_resp.json()[0]["ano_modelo"] == 2016

    # Segunda chamada deve atingir o cache sem disparar httpx
    price_cached = await client.get("/api/v1/brasilapi/fipe/preco/005340-6", headers=headers)
    assert price_cached.status_code == 200
    assert len(calls) == 5

    # Suporte a tabela_referencia opcional
    ref_resp = await client.get(
        "/api/v1/brasilapi/fipe/marcas/carros?tabela_referencia=315", headers=headers
    )
    assert ref_resp.status_code == 200
    assert ref_resp.json() == [{"nome": "Fiat", "valor": "21"}]

    invalid_type = await client.get("/api/v1/brasilapi/fipe/marcas/barcos", headers=headers)
    assert invalid_type.status_code == 400


@pytest.mark.asyncio
async def test_brasilapi_fipe_parallelum_fallback_and_code_index(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.slices.brasilapi import service as brasilapi_service

    _, headers = await _setup_workspace(client)
    brasilapi_service._CACHE.clear()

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
            if "brasilapi.com.br" in url:
                return _FakeResp(500, {"message": "upstream down"})
            if url.endswith("/fipe/api/v1/carros/marcas"):
                return _FakeResp(200, [{"nome": "Fiat", "codigo": "21"}])
            if url.endswith("/fipe/api/v1/carros/marcas/21/modelos"):
                return _FakeResp(200, {"modelos": [{"nome": "Palio 1.0", "codigo": 4828}]})
            if url.endswith("/fipe/api/v1/carros/marcas/21/modelos/4828/anos"):
                return _FakeResp(200, [{"nome": "2009 Flex", "codigo": "2009-5"}])
            if url.endswith("/fipe/api/v1/carros/marcas/21/modelos/4828/anos/2009-5"):
                return _FakeResp(
                    200,
                    {
                        "TipoVeiculo": 1,
                        "Valor": "R$ 23.697,00",
                        "Marca": "Fiat",
                        "Modelo": "Palio 1.0 ECONOMY Fire Flex",
                        "AnoModelo": 2009,
                        "Combustivel": "Flex",
                        "CodigoFipe": "001267-0",
                        "MesReferencia": "dezembro de 2026",
                        "SiglaCombustivel": "F",
                    },
                )
            return _FakeResp(404, {})

    monkeypatch.setattr(brasilapi_service.httpx, "AsyncClient", _FakeAsyncClient)

    brands = await client.get("/api/v1/brasilapi/fipe/marcas/carros", headers=headers)
    assert brands.status_code == 200
    assert brands.json() == [{"nome": "Fiat", "valor": "21"}]

    models = await client.get("/api/v1/brasilapi/fipe/veiculos/carros/21", headers=headers)
    assert models.status_code == 200
    assert models.json() == [{"modelo": "Palio 1.0", "valor": "4828"}]

    years = await client.get("/api/v1/brasilapi/fipe/anos/carros/21/4828", headers=headers)
    assert years.status_code == 200
    assert years.json() == [{"nome": "2009 Flex", "valor": "2009-5"}]

    detail = await client.get(
        "/api/v1/brasilapi/fipe/detalhes/carros/21/4828/2009-5", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["source"] == "parallelum"
    assert detail.json()["codigo_fipe"] == "001267-0"
    assert detail.json()["price_cents"] == 2369700

    # /preco/001267-0 deve responder usando o índice local alimentado por /detalhes
    indexed_price = await client.get("/api/v1/brasilapi/fipe/preco/001267-0", headers=headers)
    assert indexed_price.status_code == 200
    assert indexed_price.json()[0]["price_cents"] == 2369700

    # Código não indexado com upstream 500 retorna 503 amigável
    missing_price = await client.get("/api/v1/brasilapi/fipe/preco/999999-9", headers=headers)
    assert missing_price.status_code == 503


@pytest.mark.asyncio
async def test_brasilapi_banks_pix_dias_uteis_and_http_errors(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.slices.brasilapi import service as brasilapi_service

    _, headers = await _setup_workspace(client)
    brasilapi_service._CACHE.clear()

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
            if url.endswith("/banks/v1"):
                return _FakeResp(
                    200,
                    [
                        {
                            "ispb": "00000000",
                            "name": "BCO DO BRASIL S.A.",
                            "code": 1,
                            "fullName": "Banco do Brasil S.A.",
                            "logo_url": "https://cdn.jsdelivr.net/npm/logos-bancos-br@0/logos/svg/00000000.svg",
                            "localizacao_sede": "Brasília-DF",
                        }
                    ],
                )
            if url.endswith("/pix/v1/participants"):
                return _FakeResp(
                    200,
                    [
                        {
                            "ispb": "18236120",
                            "nome": "NU PAGAMENTOS S.A.",
                            "nome_reduzido": "NUBANK",
                            "modalidade_participacao": "Provedor de Conta Transacional",
                            "tipo_participacao": "Direta",
                            "inicio_operacao": "2020-11-16",
                        }
                    ],
                )
            if "/diasuteis/v1" in url:
                return _FakeResp(200, {"diasUteis": ["2026-12-01", "2026-12-02", "2026-12-03"]})
            if url.endswith("/cnpj/v1/11111111111111"):
                return _FakeResp(429, {"message": "rate limit"})
            if url.endswith("/cnpj/v1/22222222222222"):
                return _FakeResp(503, {"message": "provider unavailable"})
            return _FakeResp(404, {"message": "Not found"})

    monkeypatch.setattr(brasilapi_service.httpx, "AsyncClient", _FakeAsyncClient)

    banks = await client.get("/api/v1/brasilapi/banks?q=brasil", headers=headers)
    assert banks.status_code == 200
    assert banks.json()[0]["logo_url"].endswith("00000000.svg")
    assert banks.json()[0]["localizacao_sede"] == "Brasília-DF"

    pix = await client.get("/api/v1/brasilapi/pix/participantes?q=nu", headers=headers)
    assert pix.status_code == 200
    assert pix.json()[0]["ispb"] == "18236120"

    bd = await client.get(
        "/api/v1/brasilapi/dias-uteis?data_inicial=2026-12-01&data_final=2026-12-03",
        headers=headers,
    )
    assert bd.status_code == 200
    assert bd.json()["total_dias_uteis"] == 3

    bd_invalid = await client.get(
        "/api/v1/brasilapi/dias-uteis?data_inicial=2026-12-10&data_final=2026-12-01",
        headers=headers,
    )
    assert bd_invalid.status_code == 400

    bd_too_long = await client.get(
        "/api/v1/brasilapi/dias-uteis?data_inicial=2025-01-01&data_final=2027-01-01",
        headers=headers,
    )
    assert bd_too_long.status_code == 400

    cnpj_429 = await client.get("/api/v1/brasilapi/cnpj/11111111111111", headers=headers)
    assert cnpj_429.status_code == 429

    cnpj_503 = await client.get("/api/v1/brasilapi/cnpj/22222222222222", headers=headers)
    assert cnpj_503.status_code == 503
