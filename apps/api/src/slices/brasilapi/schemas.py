from typing import Any

from pydantic import BaseModel, Field


class BrasilApiSocioItem(BaseModel):
    nome_socio: str
    qualificacao_socio: str | None = None
    faixa_etaria: str | None = None


class BrasilApiCnpjResponse(BaseModel):
    cnpj: str
    razao_social: str
    nome_fantasia: str | None = None
    situacao_cadastral: str
    data_inicio_atividade: str | None = None
    cnae_fiscal: int | str | None = None
    cnae_fiscal_descricao: str | None = None
    porte: str | None = None
    natureza_juridica: str | None = None
    capital_social: float | None = None
    opcao_pelo_simples: bool | None = None
    opcao_pelo_mei: bool | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cep: str | None = None
    municipio: str | None = None
    uf: str | None = None
    ddd_telefone_1: str | None = None
    email: str | None = None
    qsa: list[BrasilApiSocioItem] = Field(default_factory=list)
    cached: bool = False


class BrasilApiCepResponse(BaseModel):
    cep: str
    state: str
    city: str
    neighborhood: str | None = None
    street: str | None = None
    service: str | None = None
    latitude: str | None = None
    longitude: str | None = None
    cached: bool = False


class BrasilApiDddResponse(BaseModel):
    ddd: str
    state: str
    state_name: str
    cities: list[str] = Field(default_factory=list)
    cached: bool = False


class BrasilApiFeriadoItem(BaseModel):
    date: str
    name: str
    type: str = "national"


class BrasilApiBankItem(BaseModel):
    ispb: str
    name: str
    code: int | None = None
    fullName: str | None = None
    logo_url: str | None = None
    localizacao_sede: str | None = None


class BrasilApiPixParticipantItem(BaseModel):
    ispb: str
    nome: str
    nome_reduzido: str | None = None
    modalidade_participacao: str | None = None
    tipo_participacao: str | None = None
    inicio_operacao: str | None = None


class BrasilApiBusinessDaysResponse(BaseModel):
    data_inicial: str
    data_final: str
    total_dias_uteis: int
    dias_uteis: list[str] = Field(default_factory=list)
    cached: bool = False


class BrasilApiIbgeUfItem(BaseModel):
    id: int
    sigla: str
    nome: str
    regiao: str | None = None


class BrasilApiIbgeMunicipioItem(BaseModel):
    nome: str
    codigo_ibge: str


class BrasilApiFipeBrandItem(BaseModel):
    nome: str
    valor: str


class BrasilApiFipeModelItem(BaseModel):
    modelo: str
    valor: str | None = None


class BrasilApiFipeYearItem(BaseModel):
    nome: str
    valor: str


class BrasilApiFipePriceItem(BaseModel):
    valor: str
    marca: str
    modelo: str
    ano_modelo: int
    combustivel: str
    codigo_fipe: str
    mes_referencia: str
    tipo_veiculo: int | None = None
    sigla_combustivel: str | None = None
    price_cents: int | None = None


class BrasilApiFipeDetailResponse(BrasilApiFipePriceItem):
    source: str = "brasilapi"
    cached: bool = False


class BrasilApiContactEnrichRequest(BaseModel):
    cnpj: str | None = Field(default=None, max_length=30)
    cep: str | None = Field(default=None, max_length=20)
    auto_ddd: bool = True


class BrasilApiStatusResponse(BaseModel):
    provider: str = "https://brasilapi.com.br/api"
    cache_entries: int
    cache_hits: int
    services: list[dict[str, Any]]
