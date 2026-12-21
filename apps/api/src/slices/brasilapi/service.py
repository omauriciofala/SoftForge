import datetime
import json
import os
import time
import uuid
from typing import Any

import httpx
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, NotFoundException
from src.slices.brasilapi.schemas import (
    BrasilApiBankItem,
    BrasilApiBusinessDaysResponse,
    BrasilApiCepResponse,
    BrasilApiCnpjResponse,
    BrasilApiContactEnrichRequest,
    BrasilApiDddResponse,
    BrasilApiFeriadoItem,
    BrasilApiFipeBrandItem,
    BrasilApiFipeDetailResponse,
    BrasilApiFipeModelItem,
    BrasilApiFipePriceItem,
    BrasilApiFipeYearItem,
    BrasilApiIbgeMunicipioItem,
    BrasilApiIbgeUfItem,
    BrasilApiPixParticipantItem,
    BrasilApiSocioItem,
    BrasilApiStatusResponse,
)

BRASILAPI_BASE_URL = "https://brasilapi.com.br/api"
PARALLELUM_FIPE_BASE_URL = "https://parallelum.com.br/fipe/api/v1"
_REDIS_CACHE_PREFIX = "brasilapi:v1:"
_FIPE_CODE_INDEX_TTL_SECONDS = 30 * 86400

# Cache L1 em memória com TTL (key -> (expires_at, payload)) + Redis L2 opcional
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_HITS = 0
_REDIS_CLIENT: Redis | None = None
_REDIS_INIT_FAILED = False

# Mapa oficial dos 67 DDDs brasileiros (Anatel) -> (UF, Nome do Estado)
DDD_TO_STATE: dict[str, tuple[str, str]] = {
    "11": ("SP", "São Paulo"),
    "12": ("SP", "São Paulo"),
    "13": ("SP", "São Paulo"),
    "14": ("SP", "São Paulo"),
    "15": ("SP", "São Paulo"),
    "16": ("SP", "São Paulo"),
    "17": ("SP", "São Paulo"),
    "18": ("SP", "São Paulo"),
    "19": ("SP", "São Paulo"),
    "21": ("RJ", "Rio de Janeiro"),
    "22": ("RJ", "Rio de Janeiro"),
    "24": ("RJ", "Rio de Janeiro"),
    "27": ("ES", "Espírito Santo"),
    "28": ("ES", "Espírito Santo"),
    "31": ("MG", "Minas Gerais"),
    "32": ("MG", "Minas Gerais"),
    "33": ("MG", "Minas Gerais"),
    "34": ("MG", "Minas Gerais"),
    "35": ("MG", "Minas Gerais"),
    "37": ("MG", "Minas Gerais"),
    "38": ("MG", "Minas Gerais"),
    "41": ("PR", "Paraná"),
    "42": ("PR", "Paraná"),
    "43": ("PR", "Paraná"),
    "44": ("PR", "Paraná"),
    "45": ("PR", "Paraná"),
    "46": ("PR", "Paraná"),
    "47": ("SC", "Santa Catarina"),
    "48": ("SC", "Santa Catarina"),
    "49": ("SC", "Santa Catarina"),
    "51": ("RS", "Rio Grande do Sul"),
    "53": ("RS", "Rio Grande do Sul"),
    "54": ("RS", "Rio Grande do Sul"),
    "55": ("RS", "Rio Grande do Sul"),
    "61": ("DF", "Distrito Federal"),
    "62": ("GO", "Goiás"),
    "63": ("TO", "Tocantins"),
    "64": ("GO", "Goiás"),
    "65": ("MT", "Mato Grosso"),
    "66": ("MT", "Mato Grosso"),
    "67": ("MS", "Mato Grosso do Sul"),
    "68": ("AC", "Acre"),
    "69": ("RO", "Rondônia"),
    "71": ("BA", "Bahia"),
    "73": ("BA", "Bahia"),
    "74": ("BA", "Bahia"),
    "75": ("BA", "Bahia"),
    "77": ("BA", "Bahia"),
    "79": ("SE", "Sergipe"),
    "81": ("PE", "Pernambuco"),
    "82": ("AL", "Alagoas"),
    "83": ("PB", "Paraíba"),
    "84": ("RN", "Rio Grande do Norte"),
    "85": ("CE", "Ceará"),
    "86": ("PI", "Piauí"),
    "87": ("PE", "Pernambuco"),
    "88": ("CE", "Ceará"),
    "89": ("PI", "Piauí"),
    "91": ("PA", "Pará"),
    "92": ("AM", "Amazonas"),
    "93": ("PA", "Pará"),
    "94": ("PA", "Pará"),
    "95": ("RR", "Roraima"),
    "96": ("AP", "Amapá"),
    "97": ("AM", "Amazonas"),
    "98": ("MA", "Maranhão"),
    "99": ("MA", "Maranhão"),
}

UF_FALLBACK_LIST: list[dict[str, Any]] = [
    {"id": 12, "sigla": "AC", "nome": "Acre", "regiao": "Norte"},
    {"id": 27, "sigla": "AL", "nome": "Alagoas", "regiao": "Nordeste"},
    {"id": 16, "sigla": "AP", "nome": "Amapá", "regiao": "Norte"},
    {"id": 13, "sigla": "AM", "nome": "Amazonas", "regiao": "Norte"},
    {"id": 29, "sigla": "BA", "nome": "Bahia", "regiao": "Nordeste"},
    {"id": 23, "sigla": "CE", "nome": "Ceará", "regiao": "Nordeste"},
    {"id": 53, "sigla": "DF", "nome": "Distrito Federal", "regiao": "Centro-Oeste"},
    {"id": 32, "sigla": "ES", "nome": "Espírito Santo", "regiao": "Sudeste"},
    {"id": 52, "sigla": "GO", "nome": "Goiás", "regiao": "Centro-Oeste"},
    {"id": 21, "sigla": "MA", "nome": "Maranhão", "regiao": "Nordeste"},
    {"id": 51, "sigla": "MT", "nome": "Mato Grosso", "regiao": "Centro-Oeste"},
    {"id": 50, "sigla": "MS", "nome": "Mato Grosso do Sul", "regiao": "Centro-Oeste"},
    {"id": 31, "sigla": "MG", "nome": "Minas Gerais", "regiao": "Sudeste"},
    {"id": 15, "sigla": "PA", "nome": "Pará", "regiao": "Norte"},
    {"id": 25, "sigla": "PB", "nome": "Paraíba", "regiao": "Nordeste"},
    {"id": 41, "sigla": "PR", "nome": "Paraná", "regiao": "Sul"},
    {"id": 26, "sigla": "PE", "nome": "Pernambuco", "regiao": "Nordeste"},
    {"id": 22, "sigla": "PI", "nome": "Piauí", "regiao": "Nordeste"},
    {"id": 33, "sigla": "RJ", "nome": "Rio de Janeiro", "regiao": "Sudeste"},
    {"id": 24, "sigla": "RN", "nome": "Rio Grande do Norte", "regiao": "Nordeste"},
    {"id": 43, "sigla": "RS", "nome": "Rio Grande do Sul", "regiao": "Sul"},
    {"id": 11, "sigla": "RO", "nome": "Rondônia", "regiao": "Norte"},
    {"id": 14, "sigla": "RR", "nome": "Roraima", "regiao": "Norte"},
    {"id": 42, "sigla": "SC", "nome": "Santa Catarina", "regiao": "Sul"},
    {"id": 35, "sigla": "SP", "nome": "São Paulo", "regiao": "Sudeste"},
    {"id": 28, "sigla": "SE", "nome": "Sergipe", "regiao": "Nordeste"},
    {"id": 17, "sigla": "TO", "nome": "Tocantins", "regiao": "Norte"},
]


def _cache_get(key: str) -> Any | None:
    global _CACHE_HITS
    entry = _CACHE.get(key)
    if not entry:
        return None
    expires_at, val = entry
    if time.time() > expires_at:
        _CACHE.pop(key, None)
        return None
    _CACHE_HITS += 1
    return val


def _cache_set(key: str, val: Any, ttl_seconds: int = 86400) -> None:
    _CACHE[key] = (time.time() + ttl_seconds, val)


def _get_redis_client() -> Redis | None:
    global _REDIS_CLIENT, _REDIS_INIT_FAILED
    if os.getenv("TESTING") == "1" or _REDIS_INIT_FAILED:
        return None
    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT
    redis_url = (getattr(settings, "REDIS_URL", "") or "").strip()
    if not redis_url:
        return None
    try:
        _REDIS_CLIENT = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.5,
        )
        return _REDIS_CLIENT
    except Exception:
        _REDIS_INIT_FAILED = True
        return None


async def _cache_get_async(key: str) -> Any | None:
    global _CACHE_HITS
    local = _cache_get(key)
    if local is not None:
        return local
    redis_client = _get_redis_client()
    if redis_client is None:
        return None
    try:
        raw = await redis_client.get(f"{_REDIS_CACHE_PREFIX}{key}")
        if raw is None:
            return None
        val = json.loads(raw)
        ttl = await redis_client.ttl(f"{_REDIS_CACHE_PREFIX}{key}")
        l1_ttl = max(60, min(int(ttl), 3600)) if isinstance(ttl, int) and ttl > 0 else 300
        _cache_set(key, val, ttl_seconds=l1_ttl)
        _CACHE_HITS += 1
        return val
    except Exception:
        return None


async def _cache_set_async(key: str, val: Any, ttl_seconds: int = 86400) -> None:
    _cache_set(key, val, ttl_seconds=ttl_seconds)
    redis_client = _get_redis_client()
    if redis_client is None:
        return
    try:
        payload = json.dumps(val, ensure_ascii=False)
        await redis_client.setex(f"{_REDIS_CACHE_PREFIX}{key}", ttl_seconds, payload)
    except Exception:
        return


def _raise_upstream_error(
    resp: httpx.Response,
    *,
    service_label: str,
    not_found_msg: str,
    bad_request_code: str,
    bad_request_msg: str,
) -> None:
    if resp.status_code == 404:
        raise NotFoundException(message=not_found_msg)
    if resp.status_code == 429:
        raise AppException(
            message=f"Limite de consultas excedido na BrasilAPI ({service_label}). Tente novamente em instantes.",
            status_code=429,
            code="BRASILAPI_RATE_LIMITED",
        )
    if resp.status_code >= 500:
        raise AppException(
            message=f"Fonte de dados temporariamente indisponível ({service_label}).",
            status_code=503,
            code="BRASILAPI_UNAVAILABLE",
        )
    raise AppException(
        message=bad_request_msg,
        status_code=400,
        code=bad_request_code,
    )


def resolve_brazil_ddd_from_phone(phone: str | None) -> tuple[str, str, str] | None:
    """
    Extrai o DDD de um telefone brasileiro (+55DD... ou DD9...) e retorna (ddd, uf, nome_estado).
    Execução local O(1) (< 0.1ms) ideal para enriquecimento automático de contatos de WhatsApp.
    """
    if not phone:
        return None
    digits = "".join(c for c in str(phone) if c.isdigit())
    if digits.startswith("55") and len(digits) in (12, 13):
        ddd = digits[2:4]
    elif len(digits) in (10, 11):
        ddd = digits[0:2]
    else:
        return None
    state_info = DDD_TO_STATE.get(ddd)
    if not state_info:
        return None
    return ddd, state_info[0], state_info[1]


def get_brasilapi_status() -> BrasilApiStatusResponse:
    return BrasilApiStatusResponse(
        provider=BRASILAPI_BASE_URL,
        cache_entries=len(_CACHE),
        cache_hits=_CACHE_HITS,
        services=[
            {
                "id": "cnpj",
                "name": "CNPJ (Receita Federal)",
                "endpoint": "/api/v1/brasilapi/cnpj/{cnpj}",
                "ttl": "24h",
                "description": "Razão Social, Nome Fantasia, Situação Cadastral, CNAE, Simples/MEI, Endereço e QSA.",
            },
            {
                "id": "cep",
                "name": "CEP v2 (Multi-Provider + Geolocalização)",
                "endpoint": "/api/v1/brasilapi/cep/{cep}",
                "ttl": "30d",
                "description": "Logradouro, Bairro, Cidade, UF e Coordenadas GPS (Correios, ViaCEP, WideNet).",
            },
            {
                "id": "ddd",
                "name": "DDD (Anatel — UF e Municípios)",
                "endpoint": "/api/v1/brasilapi/ddd/{ddd}",
                "ttl": "30d",
                "description": "Estado (UF) e lista de municípios atendidos pelo código de área.",
            },
            {
                "id": "feriados",
                "name": "Feriados Nacionais",
                "endpoint": "/api/v1/brasilapi/feriados/{ano}",
                "ttl": "7d",
                "description": "Feriados nacionais fixos e móveis para validação de Agenda e Agente IA.",
            },
            {
                "id": "banks",
                "name": "Bancos (BACEN)",
                "endpoint": "/api/v1/brasilapi/banks",
                "ttl": "7d",
                "description": "Catálogo de instituições bancárias brasileiras por código COMPE, ISPB, sede e logo_url.",
            },
            {
                "id": "pix",
                "name": "Participantes PIX (BACEN)",
                "endpoint": "/api/v1/brasilapi/pix/participantes",
                "ttl": "7d",
                "description": "Lista oficial de participantes do PIX por ISPB, modalidade e tipo de participação.",
            },
            {
                "id": "dias_uteis",
                "name": "Dias Úteis",
                "endpoint": "/api/v1/brasilapi/dias-uteis",
                "ttl": "24h",
                "description": "Cálculo de dias úteis entre duas datas considerando feriados nacionais.",
            },
            {
                "id": "ibge",
                "name": "IBGE (Estados e Municípios)",
                "endpoint": "/api/v1/brasilapi/ibge/uf",
                "ttl": "30d",
                "description": "Unidades Federativas e códigos oficiais IBGE de todos os municípios.",
            },
            {
                "id": "fipe",
                "name": "Tabela FIPE (Veículos)",
                "endpoint": "/api/v1/brasilapi/fipe/marcas/{tipo}",
                "ttl": "6h",
                "description": "Fluxo completo em 4 passos (marcas, modelos, anos e detalhes) com fallback Parallelum, cache Redis e consulta por código FIPE.",
            },
        ],
    )


async def lookup_cnpj(raw_cnpj: str) -> BrasilApiCnpjResponse:
    digits = "".join(c for c in raw_cnpj if c.isdigit())
    if len(digits) != 14:
        raise AppException(
            message="CNPJ inválido. Informe os 14 dígitos numéricos.",
            status_code=400,
            code="INVALID_CNPJ",
        )

    cache_key = f"cnpj:{digits}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return BrasilApiCnpjResponse(**{**cached, "cached": True})

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/cnpj/v1/{digits}")
    except Exception as exc:
        raise AppException(
            message=f"Falha ao conectar na BrasilAPI (CNPJ): {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if resp.status_code >= 400:
        _raise_upstream_error(
            resp,
            service_label="CNPJ",
            not_found_msg=f"CNPJ {digits} não encontrado na base da Receita Federal.",
            bad_request_code="CNPJ_LOOKUP_FAILED",
            bad_request_msg="Não foi possível consultar este CNPJ na BrasilAPI.",
        )

    data = resp.json()
    qsa_raw = data.get("qsa") or []
    socios = [
        BrasilApiSocioItem(
            nome_socio=str(s.get("nome_socio") or "").strip(),
            qualificacao_socio=s.get("qualificacao_socio"),
            faixa_etaria=s.get("faixa_etaria"),
        )
        for s in qsa_raw
        if isinstance(s, dict) and s.get("nome_socio")
    ]

    situacao = str(
        data.get("descricao_situacao_cadastral")
        or data.get("situacao_cadastral")
        or "ATIVA"
    )
    normalized = {
        "cnpj": digits,
        "razao_social": str(data.get("razao_social") or "").strip(),
        "nome_fantasia": (str(data.get("nome_fantasia") or "").strip() or None),
        "situacao_cadastral": situacao,
        "data_inicio_atividade": data.get("data_inicio_atividade"),
        "cnae_fiscal": data.get("cnae_fiscal"),
        "cnae_fiscal_descricao": data.get("cnae_fiscal_descricao"),
        "porte": data.get("porte") or data.get("descricao_porte"),
        "natureza_juridica": data.get("natureza_juridica"),
        "capital_social": float(data.get("capital_social") or 0.0),
        "opcao_pelo_simples": data.get("opcao_pelo_simples"),
        "opcao_pelo_mei": data.get("opcao_pelo_mei"),
        "logradouro": data.get("logradouro"),
        "numero": data.get("numero"),
        "complemento": data.get("complemento"),
        "bairro": data.get("bairro"),
        "cep": data.get("cep"),
        "municipio": data.get("municipio"),
        "uf": data.get("uf"),
        "ddd_telefone_1": data.get("ddd_telefone_1"),
        "email": data.get("email"),
        "qsa": [s.model_dump() for s in socios],
        "cached": False,
    }
    await _cache_set_async(cache_key, normalized, ttl_seconds=86400)
    return BrasilApiCnpjResponse(**normalized)


async def lookup_cep(raw_cep: str) -> BrasilApiCepResponse:
    digits = "".join(c for c in raw_cep if c.isdigit())
    if len(digits) != 8:
        raise AppException(
            message="CEP inválido. Informe os 8 dígitos numéricos.",
            status_code=400,
            code="INVALID_CEP",
        )

    cache_key = f"cep:{digits}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return BrasilApiCepResponse(**{**cached, "cached": True})

    data: dict[str, Any] | None = None
    last_resp: httpx.Response | None = None
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/cep/v2/{digits}")
            last_resp = resp
            if resp.status_code == 404 or resp.status_code >= 500:
                resp_v1 = await client.get(f"{BRASILAPI_BASE_URL}/cep/v1/{digits}")
                last_resp = resp_v1
                if resp_v1.status_code == 200:
                    data = resp_v1.json()
            elif resp.status_code == 200:
                data = resp.json()
    except Exception as exc:
        raise AppException(
            message=f"Falha ao consultar CEP na BrasilAPI: {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if data is None and last_resp is not None and last_resp.status_code in (429,) or (
        data is None and last_resp is not None and last_resp.status_code >= 500
    ):
        _raise_upstream_error(
            last_resp,
            service_label="CEP",
            not_found_msg=f"CEP {digits} não encontrado.",
            bad_request_code="CEP_LOOKUP_FAILED",
            bad_request_msg="Não foi possível consultar este CEP na BrasilAPI.",
        )

    if not data or not data.get("state"):
        raise NotFoundException(message=f"CEP {digits} não encontrado.")

    coords = (data.get("location") or {}).get("coordinates") or {}
    normalized: dict[str, Any] = {
        "cep": digits,
        "state": str(data.get("state") or ""),
        "city": str(data.get("city") or ""),
        "neighborhood": data.get("neighborhood") or None,
        "street": data.get("street") or None,
        "service": data.get("service") or "brasilapi",
        "latitude": str(coords.get("latitude")) if coords.get("latitude") else None,
        "longitude": str(coords.get("longitude")) if coords.get("longitude") else None,
        "cached": False,
    }
    await _cache_set_async(cache_key, normalized, ttl_seconds=86400 * 30)
    return BrasilApiCepResponse(**normalized)


async def lookup_ddd(raw_ddd: str) -> BrasilApiDddResponse:
    digits = "".join(c for c in raw_ddd if c.isdigit())
    if len(digits) != 2 or digits not in DDD_TO_STATE:
        raise AppException(
            message="DDD inválido. Informe um código DDD brasileiro de 2 dígitos (ex: 11, 21, 31).",
            status_code=400,
            code="INVALID_DDD",
        )

    cache_key = f"ddd:{digits}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return BrasilApiDddResponse(**{**cached, "cached": True})

    uf, state_name = DDD_TO_STATE[digits]
    cities: list[str] = []
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/ddd/v1/{digits}")
            if resp.status_code == 200:
                payload = resp.json()
                cities = [str(c).title() for c in (payload.get("cities") or [])]
    except Exception:
        cities = []

    normalized: dict[str, Any] = {
        "ddd": digits,
        "state": uf,
        "state_name": state_name,
        "cities": sorted(cities),
        "cached": False,
    }
    await _cache_set_async(cache_key, normalized, ttl_seconds=86400 * 30)
    return BrasilApiDddResponse(**normalized)


async def lookup_feriados(ano: int) -> list[BrasilApiFeriadoItem]:
    if ano < 1900 or ano > 2199:
        raise AppException(
            message="Ano inválido para consulta de feriados (use entre 1900 e 2199).",
            status_code=400,
            code="INVALID_YEAR",
        )

    cache_key = f"feriados:{ano}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return [BrasilApiFeriadoItem(**f) for f in cached]

    items: list[dict[str, str]] = []
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/feriados/v1/{ano}")
            if resp.status_code == 200:
                raw_list = resp.json()
                if isinstance(raw_list, list):
                    items = [
                        {
                            "date": str(f.get("date") or ""),
                            "name": str(f.get("name") or ""),
                            "type": str(f.get("type") or "national"),
                        }
                        for f in raw_list
                        if isinstance(f, dict) and f.get("date")
                    ]
    except Exception:
        items = []

    if not items:
        # Fallback determinístico dos feriados nacionais fixos brasileiros
        items = [
            {"date": f"{ano}-01-01", "name": "Confraternização Mundial", "type": "national"},
            {"date": f"{ano}-04-21", "name": "Tiradentes", "type": "national"},
            {"date": f"{ano}-05-01", "name": "Dia do Trabalho", "type": "national"},
            {"date": f"{ano}-09-07", "name": "Independência do Brasil", "type": "national"},
            {"date": f"{ano}-10-12", "name": "Nossa Senhora Aparecida", "type": "national"},
            {"date": f"{ano}-11-02", "name": "Finados", "type": "national"},
            {"date": f"{ano}-11-15", "name": "Proclamação da República", "type": "national"},
            {"date": f"{ano}-11-20", "name": "Dia Nacional de Zumbi e da Consciência Negra", "type": "national"},
            {"date": f"{ano}-12-25", "name": "Natal", "type": "national"},
        ]

    await _cache_set_async(cache_key, items, ttl_seconds=86400 * 7)
    return [BrasilApiFeriadoItem(**f) for f in items]


async def lookup_banks(search_q: str | None = None) -> list[BrasilApiBankItem]:
    cache_key = "banks:all"
    banks = await _cache_get_async(cache_key)
    if not banks:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"{BRASILAPI_BASE_URL}/banks/v1")
                if resp.status_code == 200:
                    raw = resp.json()
                    banks = [
                        {
                            "ispb": str(b.get("ispb") or ""),
                            "name": str(b.get("name") or b.get("fullName") or ""),
                            "code": b.get("code"),
                            "fullName": b.get("fullName"),
                            "logo_url": (str(b.get("logo_url")).strip() or None)
                            if b.get("logo_url")
                            else None,
                            "localizacao_sede": (str(b.get("localizacao_sede")).strip() or None)
                            if b.get("localizacao_sede")
                            else None,
                        }
                        for b in raw
                        if isinstance(b, dict) and (b.get("name") or b.get("fullName"))
                    ]
        except Exception:
            banks = []
        if not banks:
            banks = [
                {"ispb": "00000000", "name": "BCO DO BRASIL S.A.", "code": 1, "fullName": "Banco do Brasil S.A.", "logo_url": None, "localizacao_sede": None},
                {"ispb": "60701190", "name": "ITAÚ UNIBANCO S.A.", "code": 341, "fullName": "Itaú Unibanco S.A.", "logo_url": None, "localizacao_sede": None},
                {"ispb": "60746948", "name": "BCO BRADESCO S.A.", "code": 237, "fullName": "Banco Bradesco S.A.", "logo_url": None, "localizacao_sede": None},
                {"ispb": "00360305", "name": "CAIXA ECONOMICA FEDERAL", "code": 104, "fullName": "Caixa Econômica Federal", "logo_url": None, "localizacao_sede": None},
                {"ispb": "90400888", "name": "BCO SANTANDER (BRASIL) S.A.", "code": 33, "fullName": "Banco Santander (Brasil) S.A.", "logo_url": None, "localizacao_sede": None},
                {"ispb": "18236120", "name": "NU PAGAMENTOS S.A.", "code": 260, "fullName": "Nu Pagamentos S.A.", "logo_url": None, "localizacao_sede": None},
                {"ispb": "00416968", "name": "BANCO INTER", "code": 77, "fullName": "Banco Inter S.A.", "logo_url": None, "localizacao_sede": None},
            ]
        await _cache_set_async(cache_key, banks, ttl_seconds=86400 * 7)

    results = [BrasilApiBankItem(**b) for b in banks]
    if search_q and search_q.strip():
        q = search_q.strip().lower()
        results = [
            b
            for b in results
            if q in b.name.lower()
            or q in (b.fullName or "").lower()
            or q in b.ispb.lower()
            or (b.code is not None and q == str(b.code))
        ]
    return results[:100]


async def lookup_pix_participants(search_q: str | None = None) -> list[BrasilApiPixParticipantItem]:
    cache_key = "pix:participants:all"
    participants = await _cache_get_async(cache_key)
    if participants is None:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(f"{BRASILAPI_BASE_URL}/pix/v1/participants")
        except Exception as exc:
            raise AppException(
                message=f"Falha ao conectar na BrasilAPI (PIX): {exc}",
                status_code=502,
                code="BRASILAPI_UNAVAILABLE",
            ) from exc

        if resp.status_code >= 400:
            _raise_upstream_error(
                resp,
                service_label="PIX",
                not_found_msg="Lista de participantes PIX não encontrada.",
                bad_request_code="PIX_LOOKUP_FAILED",
                bad_request_msg="Não foi possível consultar participantes PIX na BrasilAPI.",
            )

        raw = resp.json()
        participants = [
            {
                "ispb": str(p.get("ispb") or "").strip(),
                "nome": str(p.get("nome") or p.get("nome_reduzido") or "").strip(),
                "nome_reduzido": (str(p.get("nome_reduzido")).strip() or None)
                if p.get("nome_reduzido")
                else None,
                "modalidade_participacao": (str(p.get("modalidade_participacao")).strip() or None)
                if p.get("modalidade_participacao")
                else None,
                "tipo_participacao": (str(p.get("tipo_participacao")).strip() or None)
                if p.get("tipo_participacao")
                else None,
                "inicio_operacao": (str(p.get("inicio_operacao")).strip() or None)
                if p.get("inicio_operacao")
                else None,
            }
            for p in (raw if isinstance(raw, list) else [])
            if isinstance(p, dict) and (p.get("nome") or p.get("nome_reduzido"))
        ]
        await _cache_set_async(cache_key, participants, ttl_seconds=86400 * 7)

    results = [BrasilApiPixParticipantItem(**p) for p in participants]
    if search_q and search_q.strip():
        q = search_q.strip().lower()
        results = [
            p
            for p in results
            if q in p.nome.lower()
            or q in (p.nome_reduzido or "").lower()
            or q in p.ispb.lower()
            or q in (p.modalidade_participacao or "").lower()
        ]
    return results[:100]


async def lookup_business_days(
    data_inicial: str,
    data_final: str,
) -> BrasilApiBusinessDaysResponse:
    try:
        start_dt = datetime.date.fromisoformat((data_inicial or "").strip())
        end_dt = datetime.date.fromisoformat((data_final or "").strip())
    except ValueError as exc:
        raise AppException(
            message="Datas inválidas. Use o formato AAAA-MM-DD.",
            status_code=400,
            code="INVALID_DATE_RANGE",
        ) from exc

    if start_dt > end_dt:
        raise AppException(
            message="A data inicial deve ser menor ou igual à data final.",
            status_code=400,
            code="INVALID_DATE_RANGE",
        )
    if (end_dt - start_dt).days > 366:
        raise AppException(
            message="O intervalo máximo permitido para dias úteis é de 366 dias.",
            status_code=400,
            code="INVALID_DATE_RANGE",
        )

    start_iso = start_dt.isoformat()
    end_iso = end_dt.isoformat()
    cache_key = f"diasuteis:{start_iso}:{end_iso}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return BrasilApiBusinessDaysResponse(**{**cached, "cached": True})

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{BRASILAPI_BASE_URL}/diasuteis/v1?dataInicial={start_iso}&dataFinal={end_iso}"
            )
    except Exception as exc:
        raise AppException(
            message=f"Falha ao conectar na BrasilAPI (Dias Úteis): {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if resp.status_code >= 400:
        _raise_upstream_error(
            resp,
            service_label="Dias Úteis",
            not_found_msg="Período de dias úteis não encontrado.",
            bad_request_code="BUSINESS_DAYS_FAILED",
            bad_request_msg="Não foi possível calcular os dias úteis na BrasilAPI.",
        )

    payload = resp.json()
    raw_days = payload.get("diasUteis") or payload.get("dias_uteis") or []
    dias_uteis = [str(d).strip() for d in raw_days if str(d).strip()]
    normalized: dict[str, Any] = {
        "data_inicial": start_iso,
        "data_final": end_iso,
        "total_dias_uteis": len(dias_uteis),
        "dias_uteis": dias_uteis,
        "cached": False,
    }
    await _cache_set_async(cache_key, normalized, ttl_seconds=86400)
    return BrasilApiBusinessDaysResponse(**normalized)


async def lookup_ibge_ufs() -> list[BrasilApiIbgeUfItem]:
    cache_key = "ibge:ufs"
    cached = _cache_get(cache_key)
    if cached:
        return [BrasilApiIbgeUfItem(**u) for u in cached]

    ufs = list(UF_FALLBACK_LIST)
    _cache_set(cache_key, ufs, ttl_seconds=86400 * 30)
    return [BrasilApiIbgeUfItem(**u) for u in ufs]


async def lookup_ibge_municipios(uf: str) -> list[BrasilApiIbgeMunicipioItem]:
    clean_uf = uf.strip().upper()
    if len(clean_uf) != 2:
        raise AppException(message="UF inválida.", status_code=400, code="INVALID_UF")

    cache_key = f"ibge:mun:{clean_uf}"
    cached = await _cache_get_async(cache_key)
    if cached:
        return [BrasilApiIbgeMunicipioItem(**m) for m in cached]

    items: list[dict[str, str]] = []
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{BRASILAPI_BASE_URL}/ibge/municipios/v1/{clean_uf}?providers=dados-abertos-br,gov,wikipedia"
            )
            if resp.status_code == 200:
                raw = resp.json()
                if isinstance(raw, list):
                    items = [
                        {
                            "nome": str(m.get("nome") or "").title(),
                            "codigo_ibge": str(m.get("codigo_ibge") or ""),
                        }
                        for m in raw
                        if isinstance(m, dict) and m.get("nome")
                    ]
    except Exception:
        items = []

    if items:
        await _cache_set_async(cache_key, items, ttl_seconds=86400 * 30)
    return [BrasilApiIbgeMunicipioItem(**m) for m in items]


_FIPE_ALLOWED_TYPES = {"carros", "motos", "caminhoes"}
_FIPE_CACHE_TTL_SECONDS = 6 * 3600


def _validate_fipe_vehicle_type(vehicle_type: str) -> str:
    clean = (vehicle_type or "").strip().lower()
    if clean not in _FIPE_ALLOWED_TYPES:
        raise AppException(
            message="Tipo de veículo FIPE inválido. Use 'carros', 'motos' ou 'caminhoes'.",
            status_code=400,
            code="INVALID_FIPE_TYPE",
        )
    return clean


def _validate_fipe_ref_table(tabela_referencia: int | None) -> int | None:
    if tabela_referencia is None:
        return None
    if tabela_referencia <= 0:
        raise AppException(
            message="Código da tabela de referência FIPE inválido.",
            status_code=400,
            code="INVALID_FIPE_REFERENCE",
        )
    return tabela_referencia


def _append_ref_table(url: str, tabela_referencia: int | None) -> str:
    if tabela_referencia is None:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}tabela_referencia={tabela_referencia}"


def _should_try_parallelum(tabela_referencia: int | None) -> bool:
    return tabela_referencia is None


def _parse_brl_price_to_cents(raw_value: str | None) -> int | None:
    if not raw_value:
        return None
    digits = "".join(ch for ch in str(raw_value) if ch.isdigit())
    if not digits:
        return None
    try:
        return int(digits)
    except ValueError:
        return None


def _normalize_fipe_price_row(row: dict[str, Any], fallback_code: str = "") -> dict[str, Any]:
    valor_str = str(row.get("valor") or row.get("Valor") or "").strip()
    codigo_fipe = str(
        row.get("codigoFipe") or row.get("codigo_fipe") or row.get("CodigoFipe") or fallback_code
    ).strip()
    tipo_raw = row.get("tipoVeiculo")
    if tipo_raw is None:
        tipo_raw = row.get("tipo_veiculo")
    if tipo_raw is None:
        tipo_raw = row.get("TipoVeiculo")
    return {
        "valor": valor_str,
        "marca": str(row.get("marca") or row.get("Marca") or "").strip(),
        "modelo": str(row.get("modelo") or row.get("Modelo") or "").strip(),
        "ano_modelo": int(row.get("anoModelo") or row.get("ano_modelo") or row.get("AnoModelo") or 0),
        "combustivel": str(row.get("combustivel") or row.get("Combustivel") or "").strip(),
        "codigo_fipe": codigo_fipe,
        "mes_referencia": str(
            row.get("mesReferencia") or row.get("mes_referencia") or row.get("MesReferencia") or ""
        ).strip(),
        "tipo_veiculo": tipo_raw,
        "sigla_combustivel": row.get("siglaCombustivel")
        or row.get("sigla_combustivel")
        or row.get("SiglaCombustivel"),
        "price_cents": _parse_brl_price_to_cents(valor_str),
    }


async def _index_fipe_code_items(fipe_code: str, new_items: list[dict[str, Any]]) -> None:
    clean_code = (fipe_code or "").strip()
    if not clean_code or not new_items:
        return
    idx_key = f"fipe:code_index:{clean_code}"
    existing = await _cache_get_async(idx_key)
    by_variant: dict[tuple[int, str], dict[str, Any]] = {}
    for row in existing if isinstance(existing, list) else []:
        if isinstance(row, dict):
            key = (int(row.get("ano_modelo") or 0), str(row.get("combustivel") or "").lower())
            by_variant[key] = row
    for row in new_items:
        if isinstance(row, dict):
            key = (int(row.get("ano_modelo") or 0), str(row.get("combustivel") or "").lower())
            by_variant[key] = {k: v for k, v in row.items() if k not in ("source", "cached")}
    await _cache_set_async(idx_key, list(by_variant.values()), ttl_seconds=_FIPE_CODE_INDEX_TTL_SECONDS)


async def lookup_fipe_brands(
    vehicle_type: str,
    tabela_referencia: int | None = None,
) -> list[BrasilApiFipeBrandItem]:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    ref_table = _validate_fipe_ref_table(tabela_referencia)
    cache_key = f"fipe:brands:{clean_type}:{ref_table or 'latest'}"
    cached = await _cache_get_async(cache_key)
    if cached is not None:
        return [BrasilApiFipeBrandItem(**item) for item in cached]

    items: list[dict[str, str]] = []
    primary_resp: httpx.Response | None = None
    primary_exc: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            primary_resp = await client.get(
                _append_ref_table(f"{BRASILAPI_BASE_URL}/fipe/marcas/v1/{clean_type}", ref_table)
            )
            if primary_resp.status_code == 200:
                raw = primary_resp.json()
                items = [
                    {"nome": str(row.get("nome") or "").strip(), "valor": str(row.get("valor") or "").strip()}
                    for row in (raw if isinstance(raw, list) else [])
                    if isinstance(row, dict) and row.get("nome") and row.get("valor") is not None
                ]
    except Exception as exc:
        primary_exc = exc

    can_fallback = _should_try_parallelum(ref_table) and (
        primary_exc is not None
        or (primary_resp is not None and (primary_resp.status_code == 429 or primary_resp.status_code >= 500))
    )
    if not items and can_fallback:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                fb_resp = await client.get(f"{PARALLELUM_FIPE_BASE_URL}/{clean_type}/marcas")
                if fb_resp.status_code == 200:
                    raw_fb = fb_resp.json()
                    items = [
                        {"nome": str(row.get("nome") or "").strip(), "valor": str(row.get("codigo") or "").strip()}
                        for row in (raw_fb if isinstance(raw_fb, list) else [])
                        if isinstance(row, dict) and row.get("nome") and row.get("codigo") is not None
                    ]
        except Exception:
            pass

    if not items:
        if primary_resp is not None and primary_resp.status_code >= 400:
            _raise_upstream_error(
                primary_resp,
                service_label="FIPE Marcas",
                not_found_msg=f"Marcas FIPE não encontradas para '{clean_type}'.",
                bad_request_code="FIPE_LOOKUP_FAILED",
                bad_request_msg="Não foi possível consultar marcas FIPE na BrasilAPI.",
            )
        if primary_exc is not None:
            raise AppException(
                message=f"Falha ao conectar na BrasilAPI (FIPE Marcas): {primary_exc}",
                status_code=503,
                code="BRASILAPI_UNAVAILABLE",
            ) from primary_exc

    await _cache_set_async(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipeBrandItem(**item) for item in items]


async def lookup_fipe_models(
    vehicle_type: str,
    brand_code: str,
    tabela_referencia: int | None = None,
) -> list[BrasilApiFipeModelItem]:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    clean_brand = (brand_code or "").strip()
    ref_table = _validate_fipe_ref_table(tabela_referencia)
    if not clean_brand:
        raise AppException(
            message="Código da marca FIPE é obrigatório.",
            status_code=400,
            code="INVALID_FIPE_BRAND",
        )

    cache_key = f"fipe:models:{clean_type}:{clean_brand}:{ref_table or 'latest'}"
    cached = await _cache_get_async(cache_key)
    if cached is not None:
        return [BrasilApiFipeModelItem(**item) for item in cached]

    items: list[dict[str, Any]] = []
    primary_resp: httpx.Response | None = None
    primary_exc: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            primary_resp = await client.get(
                _append_ref_table(
                    f"{BRASILAPI_BASE_URL}/fipe/veiculos/v1/{clean_type}/{clean_brand}",
                    ref_table,
                )
            )
            if primary_resp.status_code == 200:
                raw = primary_resp.json()
                items = [
                    {
                        "modelo": str(row.get("modelo") or "").strip(),
                        "valor": str(row.get("valor")).strip() if row.get("valor") is not None else None,
                    }
                    for row in (raw if isinstance(raw, list) else [])
                    if isinstance(row, dict) and row.get("modelo")
                ]
    except Exception as exc:
        primary_exc = exc

    can_fallback = _should_try_parallelum(ref_table) and (
        primary_exc is not None
        or (primary_resp is not None and (primary_resp.status_code == 429 or primary_resp.status_code >= 500))
    )
    if not items and can_fallback:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                fb_resp = await client.get(
                    f"{PARALLELUM_FIPE_BASE_URL}/{clean_type}/marcas/{clean_brand}/modelos"
                )
                if fb_resp.status_code == 200:
                    raw_fb = fb_resp.json()
                    modelos_fb = raw_fb.get("modelos") if isinstance(raw_fb, dict) else []
                    items = [
                        {
                            "modelo": str(row.get("nome") or "").strip(),
                            "valor": str(row.get("codigo")).strip() if row.get("codigo") is not None else None,
                        }
                        for row in (modelos_fb if isinstance(modelos_fb, list) else [])
                        if isinstance(row, dict) and row.get("nome")
                    ]
        except Exception:
            pass

    if not items:
        if primary_resp is not None and primary_resp.status_code >= 400:
            _raise_upstream_error(
                primary_resp,
                service_label="FIPE Veículos",
                not_found_msg=f"Modelos FIPE não encontrados para marca '{clean_brand}'.",
                bad_request_code="FIPE_LOOKUP_FAILED",
                bad_request_msg="Não foi possível consultar modelos FIPE na BrasilAPI.",
            )
        if primary_exc is not None:
            raise AppException(
                message=f"Falha ao conectar na BrasilAPI (FIPE Veículos): {primary_exc}",
                status_code=503,
                code="BRASILAPI_UNAVAILABLE",
            ) from primary_exc

    await _cache_set_async(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipeModelItem(**item) for item in items]


async def lookup_fipe_years(
    vehicle_type: str,
    brand_code: str,
    model_code: str,
    tabela_referencia: int | None = None,
) -> list[BrasilApiFipeYearItem]:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    clean_brand = (brand_code or "").strip()
    clean_model = (model_code or "").strip()
    ref_table = _validate_fipe_ref_table(tabela_referencia)
    if not clean_brand or not clean_model:
        raise AppException(
            message="Códigos de marca e modelo FIPE são obrigatórios.",
            status_code=400,
            code="INVALID_FIPE_PARAMS",
        )

    cache_key = f"fipe:years:{clean_type}:{clean_brand}:{clean_model}:{ref_table or 'latest'}"
    cached = await _cache_get_async(cache_key)
    if cached is not None:
        return [BrasilApiFipeYearItem(**item) for item in cached]

    items: list[dict[str, str]] = []
    primary_resp: httpx.Response | None = None
    primary_exc: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            primary_resp = await client.get(
                _append_ref_table(
                    f"{BRASILAPI_BASE_URL}/fipe/anos/v1/{clean_type}/{clean_brand}/{clean_model}",
                    ref_table,
                )
            )
            if primary_resp.status_code == 200:
                raw = primary_resp.json()
                items = [
                    {"nome": str(row.get("nome") or "").strip(), "valor": str(row.get("valor") or "").strip()}
                    for row in (raw if isinstance(raw, list) else [])
                    if isinstance(row, dict) and row.get("nome") and row.get("valor") is not None
                ]
    except Exception as exc:
        primary_exc = exc

    can_fallback = _should_try_parallelum(ref_table) and (
        primary_exc is not None
        or (primary_resp is not None and (primary_resp.status_code == 429 or primary_resp.status_code >= 500))
    )
    if not items and can_fallback:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                fb_resp = await client.get(
                    f"{PARALLELUM_FIPE_BASE_URL}/{clean_type}/marcas/{clean_brand}/modelos/{clean_model}/anos"
                )
                if fb_resp.status_code == 200:
                    raw_fb = fb_resp.json()
                    items = [
                        {"nome": str(row.get("nome") or "").strip(), "valor": str(row.get("codigo") or "").strip()}
                        for row in (raw_fb if isinstance(raw_fb, list) else [])
                        if isinstance(row, dict) and row.get("nome") and row.get("codigo") is not None
                    ]
        except Exception:
            pass

    if not items:
        if primary_resp is not None and primary_resp.status_code >= 400:
            _raise_upstream_error(
                primary_resp,
                service_label="FIPE Anos",
                not_found_msg=f"Anos FIPE não encontrados para o modelo '{clean_model}'.",
                bad_request_code="FIPE_LOOKUP_FAILED",
                bad_request_msg="Não foi possível consultar anos FIPE na BrasilAPI.",
            )
        if primary_exc is not None:
            raise AppException(
                message=f"Falha ao conectar na BrasilAPI (FIPE Anos): {primary_exc}",
                status_code=503,
                code="BRASILAPI_UNAVAILABLE",
            ) from primary_exc

    await _cache_set_async(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipeYearItem(**item) for item in items]


async def lookup_fipe_details(
    vehicle_type: str,
    brand_code: str,
    model_code: str,
    year_code: str,
    tabela_referencia: int | None = None,
) -> BrasilApiFipeDetailResponse:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    clean_brand = (brand_code or "").strip()
    clean_model = (model_code or "").strip()
    clean_year = (year_code or "").strip()
    ref_table = _validate_fipe_ref_table(tabela_referencia)
    if not clean_brand or not clean_model or not clean_year:
        raise AppException(
            message="Códigos de marca, modelo e ano FIPE são obrigatórios.",
            status_code=400,
            code="INVALID_FIPE_PARAMS",
        )

    cache_key = f"fipe:details:{clean_type}:{clean_brand}:{clean_model}:{clean_year}:{ref_table or 'latest'}"
    cached = await _cache_get_async(cache_key)
    if cached is not None:
        return BrasilApiFipeDetailResponse(**{**cached, "cached": True})

    detail: dict[str, Any] | None = None
    source = "brasilapi"
    primary_resp: httpx.Response | None = None
    primary_exc: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            primary_resp = await client.get(
                _append_ref_table(
                    f"{BRASILAPI_BASE_URL}/fipe/detalhes/v1/{clean_type}/{clean_brand}/{clean_model}/{clean_year}",
                    ref_table,
                )
            )
            if primary_resp.status_code == 200:
                raw = primary_resp.json()
                if isinstance(raw, dict) and (raw.get("valor") or raw.get("Valor")):
                    detail = _normalize_fipe_price_row(raw)
                    source = "brasilapi"
    except Exception as exc:
        primary_exc = exc

    can_fallback = _should_try_parallelum(ref_table) and (
        primary_exc is not None
        or (primary_resp is not None and (primary_resp.status_code == 429 or primary_resp.status_code >= 500))
    )
    if detail is None and can_fallback:
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                fb_resp = await client.get(
                    f"{PARALLELUM_FIPE_BASE_URL}/{clean_type}/marcas/{clean_brand}/modelos/{clean_model}/anos/{clean_year}"
                )
                if fb_resp.status_code == 200:
                    raw_fb = fb_resp.json()
                    if isinstance(raw_fb, dict) and (raw_fb.get("Valor") or raw_fb.get("valor")):
                        detail = _normalize_fipe_price_row(raw_fb)
                        source = "parallelum"
        except Exception:
            pass

    if detail is None:
        if primary_resp is not None and primary_resp.status_code >= 400:
            _raise_upstream_error(
                primary_resp,
                service_label="FIPE Detalhes",
                not_found_msg="Detalhes FIPE não encontrados para os parâmetros informados.",
                bad_request_code="FIPE_LOOKUP_FAILED",
                bad_request_msg="Não foi possível consultar detalhes FIPE na BrasilAPI.",
            )
        if primary_exc is not None:
            raise AppException(
                message=f"Falha ao conectar na BrasilAPI (FIPE Detalhes): {primary_exc}",
                status_code=503,
                code="BRASILAPI_UNAVAILABLE",
            ) from primary_exc
        raise NotFoundException(message="Detalhes FIPE não encontrados para os parâmetros informados.")

    payload = {**detail, "source": source, "cached": False}
    await _cache_set_async(cache_key, payload, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    if ref_table is None and detail.get("codigo_fipe"):
        await _index_fipe_code_items(detail["codigo_fipe"], [detail])
    return BrasilApiFipeDetailResponse(**payload)


async def lookup_fipe_price(
    fipe_code: str,
    tabela_referencia: int | None = None,
) -> list[BrasilApiFipePriceItem]:
    clean_code = (fipe_code or "").strip()
    ref_table = _validate_fipe_ref_table(tabela_referencia)
    if not clean_code:
        raise AppException(
            message="Código FIPE é obrigatório.",
            status_code=400,
            code="INVALID_FIPE_CODE",
        )

    cache_key = f"fipe:price:{clean_code}:{ref_table or 'latest'}"
    cached = await _cache_get_async(cache_key)
    if cached is not None:
        return [BrasilApiFipePriceItem(**item) for item in cached]

    primary_resp: httpx.Response | None = None
    primary_exc: Exception | None = None
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            primary_resp = await client.get(
                _append_ref_table(f"{BRASILAPI_BASE_URL}/fipe/preco/v1/{clean_code}", ref_table)
            )
    except Exception as exc:
        primary_exc = exc

    if primary_resp is not None and primary_resp.status_code == 200:
        raw = primary_resp.json()
        items = [
            _normalize_fipe_price_row(row, fallback_code=clean_code)
            for row in (raw if isinstance(raw, list) else [])
            if isinstance(row, dict)
        ]
        if not items:
            raise NotFoundException(message=f"Nenhum preço encontrado para o código FIPE '{clean_code}'.")
        await _cache_set_async(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
        if ref_table is None:
            await _index_fipe_code_items(clean_code, items)
        return [BrasilApiFipePriceItem(**item) for item in items]

    if primary_resp is not None and primary_resp.status_code == 404:
        raise NotFoundException(message=f"Código FIPE '{clean_code}' não encontrado.")

    if ref_table is None:
        indexed = await _cache_get_async(f"fipe:code_index:{clean_code}")
        if isinstance(indexed, list) and indexed:
            return [BrasilApiFipePriceItem(**item) for item in indexed]

    if primary_resp is not None and primary_resp.status_code == 429:
        raise AppException(
            message="Limite de consultas excedido na BrasilAPI (FIPE Preço). Tente novamente em instantes.",
            status_code=429,
            code="BRASILAPI_RATE_LIMITED",
        )

    if primary_exc is not None or (primary_resp is not None and primary_resp.status_code >= 500):
        raise AppException(
            message="Consulta direta por código FIPE temporariamente indisponível na fonte oficial. Utilize a busca guiada Marca → Modelo → Ano.",
            status_code=503,
            code="FIPE_UPSTREAM_UNAVAILABLE",
        )

    raise AppException(
        message="Não foi possível consultar o preço FIPE na BrasilAPI.",
        status_code=400,
        code="FIPE_LOOKUP_FAILED",
    )


async def enrich_conversa_contact_via_brasilapi(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    contact_id: uuid.UUID,
    req: BrasilApiContactEnrichRequest,
) -> dict[str, Any]:
    """
    Enriquece a Ficha de Qualificação de um Contato do Conversa usando CNPJ, CEP e/ou DDD do telefone.
    """
    try:
        from src.slices.conversa.models import ConversaContact
    except ModuleNotFoundError as exc:  # pragma: no cover - quando conversa é podada
        raise NotFoundException(message="Módulo Conversa não habilitado neste projeto.") from exc

    stmt = select(ConversaContact).where(
        ConversaContact.workspace_id == workspace_id,
        ConversaContact.id == contact_id,
    )
    res = await session.execute(stmt)
    contact = res.scalar_one_or_none()
    if not contact:
        raise NotFoundException(message="Contato não encontrado neste Workspace.")

    ficha = dict(contact.ficha or {})
    enriched_fields: dict[str, Any] = {}

    # 1. Enriquecimento automático por DDD do telefone
    if req.auto_ddd:
        ddd_info = resolve_brazil_ddd_from_phone(contact.phone or contact.wa_identity)
        if ddd_info:
            ddd, uf, state_name = ddd_info
            ficha.setdefault("ddd", ddd)
            ficha.setdefault("uf", uf)
            ficha.setdefault("estado", state_name)
            enriched_fields["ddd"] = ddd
            enriched_fields["uf"] = uf
            enriched_fields["estado"] = state_name

    # 2. Enriquecimento por CEP
    if req.cep and req.cep.strip():
        cep_data = await lookup_cep(req.cep)
        ficha["cep"] = cep_data.cep
        ficha["uf"] = cep_data.state
        ficha["cidade"] = cep_data.city
        if cep_data.neighborhood:
            ficha["bairro"] = cep_data.neighborhood
        if cep_data.street:
            ficha["logradouro"] = cep_data.street
        if cep_data.latitude and cep_data.longitude:
            ficha["coordenadas"] = f"{cep_data.latitude}, {cep_data.longitude}"
        enriched_fields.update(
            {
                "cep": cep_data.cep,
                "uf": cep_data.state,
                "cidade": cep_data.city,
                "bairro": cep_data.neighborhood,
                "logradouro": cep_data.street,
            }
        )

    # 3. Enriquecimento por CNPJ (Receita Federal)
    if req.cnpj and req.cnpj.strip():
        cnpj_data = await lookup_cnpj(req.cnpj)
        ficha["cnpj"] = cnpj_data.cnpj
        ficha["razao_social"] = cnpj_data.razao_social
        if cnpj_data.nome_fantasia:
            ficha["nome_fantasia"] = cnpj_data.nome_fantasia
        ficha["situacao_cadastral"] = cnpj_data.situacao_cadastral
        if cnpj_data.cnae_fiscal_descricao:
            ficha["cnae_principal"] = cnpj_data.cnae_fiscal_descricao
        if cnpj_data.porte:
            ficha["porte"] = cnpj_data.porte
        if cnpj_data.municipio:
            ficha["cidade"] = cnpj_data.municipio
        if cnpj_data.uf:
            ficha["uf"] = cnpj_data.uf
        if cnpj_data.cep:
            ficha["cep"] = str(cnpj_data.cep)
        if cnpj_data.logradouro:
            num = f", {cnpj_data.numero}" if cnpj_data.numero else ""
            ficha["endereco"] = f"{cnpj_data.logradouro}{num}"
        if cnpj_data.qsa:
            ficha["socios"] = ", ".join(s.nome_socio for s in cnpj_data.qsa[:3])
        if cnpj_data.email and not ficha.get("email"):
            ficha["email"] = cnpj_data.email.lower()
        enriched_fields.update(
            {
                "cnpj": cnpj_data.cnpj,
                "razao_social": cnpj_data.razao_social,
                "nome_fantasia": cnpj_data.nome_fantasia,
                "situacao_cadastral": cnpj_data.situacao_cadastral,
                "cnae_principal": cnpj_data.cnae_fiscal_descricao,
                "cidade": cnpj_data.municipio,
                "uf": cnpj_data.uf,
            }
        )

    contact.ficha = ficha
    session.add(contact)
    await session.commit()
    await session.refresh(contact)

    return {
        "contact_id": str(contact.id),
        "enriched_fields": enriched_fields,
        "ficha": contact.ficha,
    }
