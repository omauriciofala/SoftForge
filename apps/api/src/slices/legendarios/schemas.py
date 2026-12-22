from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CidadeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome: str
    uf: str
    codigo_ibge: str | None = None
    label: str | None = None


class IgrejaCreateRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=180)
    cidade_id: uuid.UUID | None = None
    ativo: bool = True


class IgrejaUpdateRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=180)
    cidade_id: uuid.UUID | None = None
    ativo: bool | None = None


class IgrejaMergeRequest(BaseModel):
    target_id: uuid.UUID
    source_ids: list[uuid.UUID] = Field(min_length=1)


class IgrejaAttachLegendariosRequest(BaseModel):
    users: list[uuid.UUID] = Field(min_length=1)


class SetorCreateRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=120)


class SetorUpdateRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=120)


class SetorMergeRequest(BaseModel):
    target_id: uuid.UUID
    source_ids: list[uuid.UUID] = Field(min_length=1)


class DashboardModulesUpdateRequest(BaseModel):
    modules: dict[str, bool]


class GaleriaItemUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=180)
    description: str | None = Field(default=None, max_length=500)


class CompleteBirthdateRequest(BaseModel):
    data_nascimento: str = Field(min_length=8, max_length=32)


class UserProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    cpf: str | None = Field(default=None, max_length=18)
    data_nascimento: str | None = Field(default=None, max_length=32)
    telefone: str | None = Field(default=None, max_length=40)
    numero_id: str | None = Field(default=None, max_length=30)
    top_numero_id: str | None = Field(default=None, max_length=60)
    evento_top_id: uuid.UUID | None = None
    cep_residencial: str | None = Field(default=None, max_length=20)
    logradouro_residencial: str | None = Field(default=None, max_length=255)
    numero_residencial: str | None = Field(default=None, max_length=40)
    complemento_residencial: str | None = Field(default=None, max_length=255)
    bairro_residencial: str | None = Field(default=None, max_length=120)
    municipio_residencial: str | None = Field(default=None, max_length=120)
    uf_residencial: str | None = Field(default=None, max_length=10)
    endereco_residencial: str | None = Field(default=None, max_length=500)
    comercial_mesmo_residencial: bool = False
    cep_comercial: str | None = Field(default=None, max_length=20)
    logradouro_comercial: str | None = Field(default=None, max_length=255)
    numero_comercial: str | None = Field(default=None, max_length=40)
    complemento_comercial: str | None = Field(default=None, max_length=120)
    bairro_comercial: str | None = Field(default=None, max_length=120)
    municipio_comercial: str | None = Field(default=None, max_length=120)
    uf_comercial: str | None = Field(default=None, max_length=4)
    endereco_comercial: str | None = Field(default=None, max_length=500)
    nome_esposa: str | None = Field(default=None, max_length=180)
    telefone_esposa: str | None = Field(default=None, max_length=30)
    igreja_id: uuid.UUID | None = None
    igreja: str | None = Field(default=None, max_length=180)
    lider_espiritual: str | None = Field(default=None, max_length=180)
    contato_lider: str | None = Field(default=None, max_length=60)
    pastor_cobertura: str | None = Field(default=None, max_length=180)
    contato_pastor: str | None = Field(default=None, max_length=60)
    celula: str | None = Field(default=None, max_length=120)
    ministerios: str | None = None
    current_password: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    password_confirmation: str | None = Field(default=None, max_length=128)
    remover_senha: bool = False


class LegendarioAdminUpsertRequest(UserProfileUpdateRequest):
    email: str | None = Field(default=None, max_length=255)
    role: str | None = Field(default="senderista", max_length=40)
    eventos: list[uuid.UUID] | None = None
    missoes: list[uuid.UUID] | None = None


class EventoUpsertRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=255)
    slug: str | None = Field(default=None, max_length=180)
    tipo: str = Field(default="generico", max_length=30)
    numero_top: int | None = Field(default=None, ge=1, le=99999)
    sem_numero: bool = False
    recorrente: bool = False
    recorrencia_dia_semana: int | None = Field(default=None, ge=0, le=6)
    recorrencia_hora_inicio: str | None = Field(default=None, max_length=8)
    recorrencia_duracao_minutos: int | None = Field(default=120, ge=1, le=43200)
    evento_pai_id: uuid.UUID | None = None
    data_inicio: datetime | str | None = None
    data_fim: datetime | str | None = None
    data_evento: datetime | str | None = None
    capacidade: int | None = Field(default=None, ge=0)
    local: str | None = Field(default=None, max_length=255)
    cidade_id: uuid.UUID | None = None
    imagem_id: uuid.UUID | None = None
    patch_servico_imagem_id: uuid.UUID | None = None
    descricao: str | None = None


class PresencaCreateRequest(BaseModel):
    evento_id: uuid.UUID
    descricao: str | None = Field(default=None, max_length=255)
    status: bool = True
    expiracao: int = Field(default=120, ge=0, le=43200)
    recorrente: bool = False
    recorrencia_dia_semana: int | None = Field(default=None, ge=0, le=6)
    recorrencia_hora_inicio: str | None = Field(default=None, max_length=8)
    observacoes: str | None = Field(default=None, max_length=255)
    legacy_id: int | None = None


class PresencaReopenRequest(BaseModel):
    expiracao: int = Field(default=120, ge=0, le=43200)


class PresencaGenerateOccurrenceRequest(BaseModel):
    data_referencia: str = Field(min_length=8, max_length=32)
    abrir_agora: bool = False
    expiracao: int | None = Field(default=None, ge=0, le=43200)


class PresencaRecurringUpdateRequest(BaseModel):
    recorrencia_dia_semana: int = Field(ge=0, le=6)
    recorrencia_hora_inicio: str = Field(pattern=r"^([01]\d|2[0-3]):([0-5]\d)$")
    expiracao: int = Field(ge=1, le=43200)
    descricao: str | None = Field(default=None, max_length=255)
    status: bool = True


class PresencaConfirmRequest(BaseModel):
    presenca_id: str | uuid.UUID
    user_id: uuid.UUID | None = None


class PresencaManualStoreRequest(BaseModel):
    presenca_id: str | uuid.UUID
    users: list[uuid.UUID] = Field(min_length=1)


class ServoUpsertRequest(BaseModel):
    person_id: uuid.UUID
    evento_top_id: uuid.UUID
    setor_id: uuid.UUID | None = None
    funcao: str = Field(default="servo", max_length=30)
    observacoes: str | None = Field(default=None, max_length=255)


class ServoUpdateRequest(BaseModel):
    evento_top_id: uuid.UUID | None = None
    setor_id: uuid.UUID | None = None
    funcao: str | None = Field(default=None, max_length=30)
    observacoes: str | None = Field(default=None, max_length=255)


class NovoTopInput(BaseModel):
    sem_numero: bool = False
    numero_top: int | None = Field(default=None, ge=1, le=99999)
    nome: str | None = Field(default=None, max_length=180)
    local: str | None = Field(default=None, max_length=180)


class PatchClaimNumeroRequest(BaseModel):
    numero_id: str = Field(min_length=1, max_length=20)


class PatchClaimPrimeiroTopRequest(BaseModel):
    evento_top_id: uuid.UUID | None = None
    novo_top: NovoTopInput | None = None


class PatchClaimServicoRequest(BaseModel):
    evento_top_id: uuid.UUID | None = None
    novo_top: NovoTopInput | None = None
    setor_id: uuid.UUID | None = None
    novo_setor_nome: str | None = Field(default=None, max_length=120)
    funcao: str = Field(default="servo", max_length=30)
    observacoes: str | None = Field(default=None, max_length=255)


class PatchUpdateServicoRequest(BaseModel):
    setor_id: uuid.UUID | None = None
    novo_setor_nome: str | None = Field(default=None, max_length=120)
    funcao: str | None = Field(default=None, max_length=30)
    observacoes: str | None = Field(default=None, max_length=255)


class PatchClaimOutroRequest(BaseModel):
    observacoes: str | None = Field(default=None, max_length=255)


class PatchCatalogoUpsertRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=140)
    categoria: str = Field(default="especial", max_length=40)
    descricao: str | None = Field(default=None, max_length=255)
    evento_id: uuid.UUID | None = None
    imagem_id: uuid.UUID | None = None
    ativo: bool = True


class PatchValidarRequest(BaseModel):
    tipo: str = Field(pattern=r"^(numero|primeiro_top|servico|outro)$")
    target_id: uuid.UUID


class PatchUpdateArteRequest(BaseModel):
    alvo_tipo: str = Field(pattern=r"^(numero|top_montanha|top_servico|setor|outro)$")
    alvo_id: uuid.UUID | None = None
    imagem_id: uuid.UUID | None = None
    remover: bool = False


class FormularioCreateRequest(BaseModel):
    titulo: str = Field(min_length=2, max_length=180)
    slug: str = Field(min_length=2, max_length=120)
    tipo: str = Field(default="captura_numeros", max_length=50)
    descricao: str | None = None
    is_open: bool = True
    expiracao: int = Field(default=0, ge=0, le=43200)
    config_json: dict[str, Any] = Field(default_factory=dict)


class FormularioReopenRequest(BaseModel):
    expiracao: int = Field(default=0, ge=0, le=43200)


class FormularioSlugUpdateRequest(BaseModel):
    slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class FormularioSubmitRequest(BaseModel):
    numero_id: str = Field(min_length=1, max_length=30)
    cpf: str = Field(min_length=11, max_length=18)
    data_nascimento: str = Field(min_length=8, max_length=32)


class CensoIdentificarRequest(BaseModel):
    cpf: str = Field(min_length=11, max_length=18)
    numero_id: str | None = Field(default=None, max_length=20)


class CensoIgrejaRegistrarRequest(BaseModel):
    cpf: str = Field(min_length=11, max_length=18)
    numero_id: str | None = Field(default=None, max_length=20)
    cidade_id: uuid.UUID
    sem_igreja: bool = False
    igreja_id: uuid.UUID | None = None
    igreja_nome: str | None = Field(default=None, max_length=180)
    nome: str | None = Field(default=None, max_length=180)
    telefone: str | None = Field(default=None, max_length=30)


class CensoServoAtuacaoItem(BaseModel):
    evento_top_id: uuid.UUID
    setor_id: uuid.UUID
    funcao: str = Field(default="servo", max_length=30)


class CensoServosRegistrarRequest(BaseModel):
    cpf: str = Field(min_length=11, max_length=18)
    numero_id: str | None = Field(default=None, max_length=20)
    nome: str | None = Field(default=None, max_length=180)
    telefone: str | None = Field(default=None, max_length=30)
    atuacoes: list[CensoServoAtuacaoItem] = Field(min_length=1, max_length=20)


class LegendarioBaseCreateRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=180)
    slug: str | None = Field(default=None, max_length=120)
    cidade: str | None = Field(default=None, max_length=120)
    uf: str | None = Field(default=None, max_length=2)
    descricao: str | None = Field(default=None, max_length=1000)
    domains: list[str] = Field(default_factory=list)
    ativo: bool = True
    is_default: bool = False


class LegendarioBaseUpdateRequest(BaseModel):
    nome: str | None = Field(default=None, min_length=2, max_length=180)
    slug: str | None = Field(default=None, max_length=120)
    cidade: str | None = Field(default=None, max_length=120)
    uf: str | None = Field(default=None, max_length=2)
    descricao: str | None = Field(default=None, max_length=1000)
    domains: list[str] | None = None
    ativo: bool | None = None
    is_default: bool | None = None


class GenericMessageResponse(BaseModel):
    message: str
    data: dict[str, Any] | None = None
    created_at: date | datetime | None = None
