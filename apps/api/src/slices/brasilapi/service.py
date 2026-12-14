import time
import uuid
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import AppException, NotFoundException
from src.slices.brasilapi.schemas import (
    BrasilApiBankItem,
    BrasilApiCepResponse,
    BrasilApiCnpjResponse,
    BrasilApiContactEnrichRequest,
    BrasilApiDddResponse,
    BrasilApiFeriadoItem,
    BrasilApiFipeBrandItem,
    BrasilApiFipeModelItem,
    BrasilApiFipePriceItem,
    BrasilApiIbgeMunicipioItem,
    BrasilApiIbgeUfItem,
    BrasilApiSocioItem,
    BrasilApiStatusResponse,
)

BRASILAPI_BASE_URL = "https://brasilapi.com.br/api"

# Cache em memória com TTL (key -> (expires_at, payload))
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_HITS = 0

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
                "name": "Bancos & Participantes PIX (BACEN)",
                "endpoint": "/api/v1/brasilapi/banks",
                "ttl": "7d",
                "description": "Catálogo de instituições bancárias brasileiras por código COMPE e ISPB.",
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
                "endpoint": "/api/v1/brasilapi/fipe/preco/{codigo_fipe}",
                "ttl": "6h",
                "description": "Marcas, modelos e valores de referência da Tabela FIPE para carros, motos e caminhões.",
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
    cached = _cache_get(cache_key)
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

    if resp.status_code == 404:
        raise NotFoundException(message=f"CNPJ {digits} não encontrado na base da Receita Federal.")
    if resp.status_code >= 400:
        raise AppException(
            message="Não foi possível consultar este CNPJ na BrasilAPI.",
            status_code=400,
            code="CNPJ_LOOKUP_FAILED",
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
    _cache_set(cache_key, normalized, ttl_seconds=86400)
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
    cached = _cache_get(cache_key)
    if cached:
        return BrasilApiCepResponse(**{**cached, "cached": True})

    data: dict[str, Any] | None = None
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/cep/v2/{digits}")
            if resp.status_code >= 400:
                resp = await client.get(f"{BRASILAPI_BASE_URL}/cep/v1/{digits}")
            if resp.status_code == 200:
                data = resp.json()
    except Exception as exc:
        raise AppException(
            message=f"Falha ao consultar CEP na BrasilAPI: {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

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
    _cache_set(cache_key, normalized, ttl_seconds=86400 * 30)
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
    cached = _cache_get(cache_key)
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
    _cache_set(cache_key, normalized, ttl_seconds=86400 * 30)
    return BrasilApiDddResponse(**normalized)


async def lookup_feriados(ano: int) -> list[BrasilApiFeriadoItem]:
    if ano < 1900 or ano > 2199:
        raise AppException(
            message="Ano inválido para consulta de feriados (use entre 1900 e 2199).",
            status_code=400,
            code="INVALID_YEAR",
        )

    cache_key = f"feriados:{ano}"
    cached = _cache_get(cache_key)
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

    _cache_set(cache_key, items, ttl_seconds=86400 * 7)
    return [BrasilApiFeriadoItem(**f) for f in items]


async def lookup_banks(search_q: str | None = None) -> list[BrasilApiBankItem]:
    cache_key = "banks:all"
    banks = _cache_get(cache_key)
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
                        }
                        for b in raw
                        if isinstance(b, dict) and (b.get("name") or b.get("fullName"))
                    ]
        except Exception:
            banks = []
        if not banks:
            banks = [
                {"ispb": "00000000", "name": "BCO DO BRASIL S.A.", "code": 1, "fullName": "Banco do Brasil S.A."},
                {"ispb": "60701190", "name": "ITAÚ UNIBANCO S.A.", "code": 341, "fullName": "Itaú Unibanco S.A."},
                {"ispb": "60746948", "name": "BCO BRADESCO S.A.", "code": 237, "fullName": "Banco Bradesco S.A."},
                {"ispb": "00360305", "name": "CAIXA ECONOMICA FEDERAL", "code": 104, "fullName": "Caixa Econômica Federal"},
                {"ispb": "90400888", "name": "BCO SANTANDER (BRASIL) S.A.", "code": 33, "fullName": "Banco Santander (Brasil) S.A."},
                {"ispb": "18236120", "name": "NU PAGAMENTOS S.A.", "code": 260, "fullName": "Nu Pagamentos S.A."},
                {"ispb": "00416968", "name": "BANCO INTER", "code": 77, "fullName": "Banco Inter S.A."},
            ]
        _cache_set(cache_key, banks, ttl_seconds=86400 * 7)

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
    cached = _cache_get(cache_key)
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
        _cache_set(cache_key, items, ttl_seconds=86400 * 30)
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


async def lookup_fipe_brands(vehicle_type: str) -> list[BrasilApiFipeBrandItem]:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    cache_key = f"fipe:brands:{clean_type}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return [BrasilApiFipeBrandItem(**item) for item in cached]

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/fipe/marcas/v1/{clean_type}")
    except Exception as exc:
        raise AppException(
            message=f"Falha ao conectar na BrasilAPI (FIPE Marcas): {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if resp.status_code == 404:
        raise NotFoundException(message=f"Marcas FIPE não encontradas para '{clean_type}'.")
    if resp.status_code >= 400:
        raise AppException(
            message="Não foi possível consultar marcas FIPE na BrasilAPI.",
            status_code=502,
            code="FIPE_LOOKUP_FAILED",
        )

    raw = resp.json()
    items = [
        {"nome": str(row.get("nome") or "").strip(), "valor": str(row.get("valor") or "").strip()}
        for row in (raw if isinstance(raw, list) else [])
        if isinstance(row, dict) and row.get("nome") and row.get("valor")
    ]
    _cache_set(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipeBrandItem(**item) for item in items]


async def lookup_fipe_models(vehicle_type: str, brand_code: str) -> list[BrasilApiFipeModelItem]:
    clean_type = _validate_fipe_vehicle_type(vehicle_type)
    clean_brand = (brand_code or "").strip()
    if not clean_brand:
        raise AppException(
            message="Código da marca FIPE é obrigatório.",
            status_code=400,
            code="INVALID_FIPE_BRAND",
        )

    cache_key = f"fipe:models:{clean_type}:{clean_brand}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return [BrasilApiFipeModelItem(**item) for item in cached]

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                f"{BRASILAPI_BASE_URL}/fipe/veiculos/v1/{clean_type}/{clean_brand}"
            )
    except Exception as exc:
        raise AppException(
            message=f"Falha ao conectar na BrasilAPI (FIPE Veículos): {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if resp.status_code == 404:
        raise NotFoundException(
            message=f"Modelos FIPE não encontrados para marca '{clean_brand}'."
        )
    if resp.status_code >= 400:
        raise AppException(
            message="Não foi possível consultar modelos FIPE na BrasilAPI.",
            status_code=502,
            code="FIPE_LOOKUP_FAILED",
        )

    raw = resp.json()
    items = [
        {"modelo": str(row.get("modelo") or "").strip()}
        for row in (raw if isinstance(raw, list) else [])
        if isinstance(row, dict) and row.get("modelo")
    ]
    _cache_set(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipeModelItem(**item) for item in items]


async def lookup_fipe_price(fipe_code: str) -> list[BrasilApiFipePriceItem]:
    clean_code = (fipe_code or "").strip()
    if not clean_code:
        raise AppException(
            message="Código FIPE é obrigatório.",
            status_code=400,
            code="INVALID_FIPE_CODE",
        )

    cache_key = f"fipe:price:{clean_code}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return [BrasilApiFipePriceItem(**item) for item in cached]

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(f"{BRASILAPI_BASE_URL}/fipe/preco/v1/{clean_code}")
    except Exception as exc:
        raise AppException(
            message=f"Falha ao conectar na BrasilAPI (FIPE Preço): {exc}",
            status_code=502,
            code="BRASILAPI_UNAVAILABLE",
        ) from exc

    if resp.status_code == 404:
        raise NotFoundException(message=f"Código FIPE '{clean_code}' não encontrado.")
    if resp.status_code >= 400:
        raise AppException(
            message="Não foi possível consultar o preço FIPE na BrasilAPI.",
            status_code=502,
            code="FIPE_LOOKUP_FAILED",
        )

    raw = resp.json()
    items: list[dict[str, Any]] = []
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict):
            continue
        valor_str = str(row.get("valor") or "").strip()
        items.append(
            {
                "valor": valor_str,
                "marca": str(row.get("marca") or "").strip(),
                "modelo": str(row.get("modelo") or "").strip(),
                "ano_modelo": int(row.get("anoModelo") or row.get("ano_modelo") or 0),
                "combustivel": str(row.get("combustivel") or "").strip(),
                "codigo_fipe": str(row.get("codigoFipe") or row.get("codigo_fipe") or clean_code).strip(),
                "mes_referencia": str(row.get("mesReferencia") or row.get("mes_referencia") or "").strip(),
                "tipo_veiculo": row.get("tipoVeiculo") if row.get("tipoVeiculo") is not None else row.get("tipo_veiculo"),
                "sigla_combustivel": row.get("siglaCombustivel") or row.get("sigla_combustivel"),
                "price_cents": _parse_brl_price_to_cents(valor_str),
            }
        )
    if not items:
        raise NotFoundException(message=f"Nenhum preço encontrado para o código FIPE '{clean_code}'.")

    _cache_set(cache_key, items, ttl_seconds=_FIPE_CACHE_TTL_SECONDS)
    return [BrasilApiFipePriceItem(**item) for item in items]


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
