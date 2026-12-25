from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class RdoLoginRequest(BaseModel):
    """Payload de login unificado do módulo RDO (e-mail, login_alias ou telefone BR)."""

    identifier: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=1, max_length=255)
    workspace_slug: str | None = Field(default=None, max_length=100)


class RdoUserSummary(BaseModel):
    """Dados seguros do usuário autenticado no contexto RDO."""

    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    is_active: bool = True
    is_superuser: bool = False


class RdoProfileSummary(BaseModel):
    """Snapshot seguro do RdoUserProfile (nunca expõe tarifas de terceiros)."""

    id: uuid.UUID | None = None
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    perfil: str
    login_alias: str | None = None
    apelido_rdo: str | None = None
    ativo: bool = True
    is_staff: bool = False
    is_admin: bool = False


class RdoAuthResponse(BaseModel):
    """Resposta de autenticação do módulo RDO."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: RdoUserSummary
    workspace_id: uuid.UUID
    workspace_slug: str
    rdo_profile: RdoProfileSummary


class RdoMeResponse(BaseModel):
    """Snapshot do usuário autenticado em GET /api/v1/rdo/auth/me."""

    user: RdoUserSummary
    workspace_id: uuid.UUID
    workspace_slug: str
    rdo_profile: RdoProfileSummary


class RdoPrestadorObraSummary(BaseModel):
    """Resumo de obra vinculada a um prestador."""

    id: uuid.UUID
    nome: str
    codigo_projeto: str | None = None
    eps: str | None = None
    ativa: bool = True
    data_inicio: str | None = None
    data_termino: str | None = None


class RdoPrestadorMeResponse(BaseModel):
    """Dados do prestador autenticado e suas obras vinculadas (sem tarifas de terceiros)."""

    profile_id: uuid.UUID
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    nome: str
    apelido_rdo: str | None = None
    login_alias: str | None = None
    perfil: str
    email: str | None = None
    whatsapp: str | None = None
    ativo: bool = True
    workspace_id: uuid.UUID
    workspace_slug: str
    obras: list[RdoPrestadorObraSummary] = Field(default_factory=list)


# =============================================================================
# Onda 2 — Obras e Cadastros Mestres
# =============================================================================


class RdoDeleteResponse(BaseModel):
    """Resposta padronizada de remoção ou desativação de registro RDO."""

    ok: bool = True
    id: uuid.UUID
    ativa: bool | None = None


class RdoObraMesDisponivel(BaseModel):
    """Competência mensal disponível em uma obra."""

    ano: int
    mes: int
    label: str


class RdoObraRead(BaseModel):
    """Obra RDO enriquecida com contadores operacionais reais e meses disponíveis."""

    id: uuid.UUID
    nome: str
    slug: str | None = None
    codigo_projeto: str | None = None
    eps: str | None = None
    codigo_deposito: str | None = None
    ticket_padrao: str | None = None
    ativa: bool = True
    data_inicio: str | None = None
    data_inicio_manual: bool = False
    data_termino: str | None = None
    total_dias_rdo: int = 0
    total_elementos: int = 0
    total_elementos_conciliados: int = 0
    total_elementos_reprovados: int = 0
    total_evidencias: int = 0
    meses_disponiveis: list[RdoObraMesDisponivel] = Field(default_factory=list)


class RdoObraCreate(BaseModel):
    """Payload de criação de obra RDO."""

    nome: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=6)
    codigo_projeto: str | None = Field(default=None, max_length=120)
    eps: str | None = Field(default=None, max_length=120)
    codigo_deposito: str | None = Field(default=None, max_length=120)
    ticket_padrao: str | None = Field(default=None, max_length=120)
    ativa: bool = True
    data_inicio: str | None = Field(default=None, max_length=30)
    data_inicio_manual: bool = False
    data_termino: str | None = Field(default=None, max_length=30)


class RdoObraUpdate(BaseModel):
    """Payload de atualização parcial de obra RDO."""

    nome: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=6)
    codigo_projeto: str | None = Field(default=None, max_length=120)
    eps: str | None = Field(default=None, max_length=120)
    codigo_deposito: str | None = Field(default=None, max_length=120)
    ticket_padrao: str | None = Field(default=None, max_length=120)
    ativa: bool | None = None
    data_inicio: str | None = Field(default=None, max_length=30)
    data_inicio_manual: bool | None = None
    data_termino: str | None = Field(default=None, max_length=30)


# --- Materiais Mestre ---


class RdoMaterialMestreRead(BaseModel):
    """Item do catálogo mestre universal de materiais SAP."""

    id: uuid.UUID
    codigo_sap: str
    descricao: str
    unidade: str
    ativo: bool = True
    suprimentos_material_id: uuid.UUID | None = None


class RdoMaterialMestreCreate(BaseModel):
    """Payload de criação de material mestre SAP."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=500)
    unidade: str = Field(default="UND", min_length=1, max_length=30)
    ativo: bool = True
    suprimentos_material_id: uuid.UUID | None = None


class RdoMaterialMestreUpdate(BaseModel):
    """Payload de atualização parcial de material mestre SAP."""

    codigo_sap: str | None = Field(default=None, min_length=1, max_length=80)
    descricao: str | None = Field(default=None, min_length=1, max_length=500)
    unidade: str | None = Field(default=None, min_length=1, max_length=30)
    ativo: bool | None = None
    suprimentos_material_id: uuid.UUID | None = None


# --- Serviços Mestre LPU ---


class RdoServicoMestreRead(BaseModel):
    """Item do catálogo mestre universal de serviços LPU."""

    id: uuid.UUID
    codigo_lpu: str
    descricao: str
    unidade: str
    ativo: bool = True
    suprimentos_service_id: uuid.UUID | None = None


class RdoServicoMestreCreate(BaseModel):
    """Payload de criação de serviço mestre LPU."""

    codigo_lpu: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=500)
    unidade: str = Field(default="UND", min_length=1, max_length=30)
    ativo: bool = True
    suprimentos_service_id: uuid.UUID | None = None


class RdoServicoMestreUpdate(BaseModel):
    """Payload de atualização parcial de serviço mestre LPU."""

    codigo_lpu: str | None = Field(default=None, min_length=1, max_length=80)
    descricao: str | None = Field(default=None, min_length=1, max_length=500)
    unidade: str | None = Field(default=None, min_length=1, max_length=30)
    ativo: bool | None = None
    suprimentos_service_id: uuid.UUID | None = None


# --- Grades (Materiais e Serviços) ---


class RdoMaterialGradeRead(BaseModel):
    """Item da grade de materiais da planilha RDO."""

    id: uuid.UUID
    tipo: str
    ordem: int
    excel_row: int
    col_qtd: str
    codigo_sap: str
    descricao: str
    unidade: str
    ativo: bool = True
    material_mestre_id: uuid.UUID | None = None


class RdoMaterialGradeCreate(BaseModel):
    """Payload de criação de item da grade de materiais."""

    tipo: str = Field(min_length=1, max_length=30)
    ordem: int | None = None
    excel_row: int = 0
    col_qtd: str = Field(default="", max_length=20)
    codigo_sap: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=500)
    unidade: str = Field(default="UND", min_length=1, max_length=30)
    ativo: bool = True
    material_mestre_id: uuid.UUID | None = None


class RdoMaterialGradeUpdate(BaseModel):
    """Payload de atualização parcial de item da grade de materiais."""

    tipo: str | None = Field(default=None, min_length=1, max_length=30)
    ordem: int | None = None
    excel_row: int | None = None
    col_qtd: str | None = Field(default=None, max_length=20)
    codigo_sap: str | None = Field(default=None, min_length=1, max_length=80)
    descricao: str | None = Field(default=None, min_length=1, max_length=500)
    unidade: str | None = Field(default=None, min_length=1, max_length=30)
    ativo: bool | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoServicoGradeMaterialInput(BaseModel):
    """Vínculo de material associado a um serviço na grade."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    quantidade: float = 1.0
    ordem: int | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoServicoGradeMaterialRead(BaseModel):
    """Leitura de material vinculado a um serviço na grade."""

    id: uuid.UUID
    codigo_sap: str
    quantidade: float
    ordem: int
    material_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoServicoGradeMateriaisUpdate(BaseModel):
    """Payload para reconciliação in-place dos materiais vinculados a um serviço da grade."""

    materiais: list[RdoServicoGradeMaterialInput] = Field(default_factory=list)


class RdoServicoGradeRead(BaseModel):
    """Item da grade de serviços com seus materiais vinculados."""

    id: uuid.UUID
    tipo: str
    ordem: int
    excel_row: int
    col_qtd: str
    lpu: str | None = None
    descricao: str
    unidade: str
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais_vinculados: list[RdoServicoGradeMaterialRead] = Field(default_factory=list)


class RdoServicoGradeCreate(BaseModel):
    """Payload de criação de serviço na grade."""

    tipo: str = Field(min_length=1, max_length=30)
    ordem: int | None = None
    excel_row: int = 0
    col_qtd: str = Field(default="", max_length=20)
    lpu: str | None = Field(default=None, max_length=80)
    descricao: str = Field(min_length=1, max_length=500)
    unidade: str = Field(default="UND", min_length=1, max_length=30)
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais_vinculados: list[RdoServicoGradeMaterialInput] | None = None


class RdoServicoGradeUpdate(BaseModel):
    """Payload de atualização parcial de serviço na grade."""

    tipo: str | None = Field(default=None, min_length=1, max_length=30)
    ordem: int | None = None
    excel_row: int | None = None
    col_qtd: str | None = Field(default=None, max_length=20)
    lpu: str | None = Field(default=None, max_length=80)
    descricao: str | None = Field(default=None, min_length=1, max_length=500)
    unidade: str | None = Field(default=None, min_length=1, max_length=30)
    ativo: bool | None = None
    servico_mestre_id: uuid.UUID | None = None
    materiais_vinculados: list[RdoServicoGradeMaterialInput] | None = None


# --- Pessoas / Prestadores ---


class RdoPessoaObraItem(BaseModel):
    """Obra vinculada a um prestador."""

    obra_id: uuid.UUID
    obra_nome: str


class RdoPessoaGrupoItem(BaseModel):
    """Grupo WhatsApp vinculado a um prestador por obra e seção."""

    id: uuid.UUID
    obra_id: uuid.UUID
    obra_nome: str
    secao: str
    group_jid: str
    group_name: str
    instance_name: str | None = None
    ativo: bool = True


class RdoPessoaRead(BaseModel):
    """Cadastro consolidado de prestador RDO (tarifas visíveis apenas para admin)."""

    id: uuid.UUID
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    nome_civil: str
    apelido_rdo: str | None = None
    email: str
    login_alias: str | None = None
    whatsapp: str | None = None
    ativo: bool = True
    preco_cto: float | None = None
    preco_sp: float | None = None
    preco_lr: float | None = None
    preco_fusao: float | None = None
    preco_metro_lancamento: float | None = None
    obras: list[RdoPessoaObraItem] = Field(default_factory=list)
    grupos: list[RdoPessoaGrupoItem] = Field(default_factory=list)


class RdoPessoaCreate(BaseModel):
    """Payload de criação/reconciliação de prestador RDO (Zero-Member)."""

    nome_civil: str = Field(min_length=2, max_length=255)
    apelido_rdo: str | None = Field(default=None, max_length=180)
    email: str | None = Field(default=None, max_length=255)
    login_alias: str | None = Field(default=None, max_length=160)
    whatsapp: str | None = Field(default=None, max_length=40)
    senha: str | None = Field(default=None, max_length=255)
    ativo: bool = True
    obra_ids: list[uuid.UUID] = Field(default_factory=list)
    preco_cto: float | None = None
    preco_sp: float | None = None
    preco_lr: float | None = None
    preco_fusao: float | None = None
    preco_metro_lancamento: float | None = None


class RdoPessoaUpdate(BaseModel):
    """Payload de atualização parcial de prestador RDO (respeita model_fields_set)."""

    nome_civil: str | None = Field(default=None, max_length=255)
    apelido_rdo: str | None = Field(default=None, max_length=180)
    email: str | None = Field(default=None, max_length=255)
    login_alias: str | None = Field(default=None, max_length=160)
    whatsapp: str | None = Field(default=None, max_length=40)
    nova_senha: str | None = Field(default=None, max_length=255)
    ativo: bool | None = None
    obra_ids: list[uuid.UUID] | None = None
    preco_cto: float | None = None
    preco_sp: float | None = None
    preco_lr: float | None = None
    preco_fusao: float | None = None
    preco_metro_lancamento: float | None = None


class RdoPessoaGrupoCreate(BaseModel):
    """Payload para vincular grupo WhatsApp a um prestador em uma obra/seção."""

    obra_id: uuid.UUID
    secao: str = Field(min_length=1, max_length=30)
    group_jid: str = Field(min_length=1, max_length=180)
    group_name: str = Field(min_length=1, max_length=255)
    instance_name: str | None = Field(default=None, max_length=120)
    ativo: bool = True


class RdoWhatsappGrupoOption(BaseModel):
    """Grupo WhatsApp (@g.us) disponível no workspace (consulta somente-leitura)."""

    group_jid: str
    group_name: str
    instance_name: str | None = None
    participant_count: int | None = None
    is_monitored: bool = True
    source: str = "whatsapp"


# --- Cabos e Lotes (Bobinas) ---


class RdoTipoCaboMaterialInput(BaseModel):
    """Material SAP vinculado a um tipo de cabo."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    ordem: int | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoTipoCaboMaterialRead(BaseModel):
    """Leitura de material SAP vinculado a um tipo de cabo."""

    id: uuid.UUID
    codigo_sap: str
    ordem: int
    material_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoTipoCaboRead(BaseModel):
    """Tipo de cabo óptico com seus materiais vinculados."""

    id: uuid.UUID
    nome: str
    categoria: str | None = None
    servico_lpu: str | None = None
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoTipoCaboMaterialRead] = Field(default_factory=list)


class RdoTipoCaboCreate(BaseModel):
    """Payload de criação de tipo de cabo."""

    nome: str = Field(min_length=1, max_length=180)
    categoria: str | None = Field(default="cabo", max_length=60)
    servico_lpu: str | None = Field(default=None, max_length=80)
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoTipoCaboMaterialInput] = Field(default_factory=list)


class RdoTipoCaboUpdate(BaseModel):
    """Payload de atualização parcial de tipo de cabo."""

    nome: str | None = Field(default=None, min_length=1, max_length=180)
    categoria: str | None = Field(default=None, max_length=60)
    servico_lpu: str | None = Field(default=None, max_length=80)
    ativo: bool | None = None
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoTipoCaboMaterialInput] | None = None


class RdoLoteCaboRead(BaseModel):
    """Lote/bobina de cabo cadastrado."""

    id: uuid.UUID
    lote: str
    tipo_cabo_id: uuid.UUID | None = None
    tipo_cabo_nome: str | None = None
    ativo: bool = True


class RdoLoteCaboCreate(BaseModel):
    """Payload de criação de lote/bobina de cabo."""

    lote: str = Field(min_length=1, max_length=120)
    tipo_cabo_id: uuid.UUID | None = None
    ativo: bool = True


class RdoLoteCaboUpdate(BaseModel):
    """Payload de atualização parcial de lote/bobina de cabo."""

    lote: str | None = Field(default=None, min_length=1, max_length=120)
    tipo_cabo_id: uuid.UUID | None = None
    ativo: bool | None = None


# --- Kits Fusão ---


class RdoKitFusaoMaterialInput(BaseModel):
    """Material componente de um kit de fusão."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    quantidade: float = 1.0
    ordem: int | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoKitFusaoMaterialRead(BaseModel):
    """Leitura de material componente de kit de fusão."""

    id: uuid.UUID
    codigo_sap: str
    quantidade: float
    ordem: int
    material_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoKitFusaoServicoInput(BaseModel):
    """Serviço LPU componente de um kit de fusão."""

    servico_lpu: str = Field(min_length=1, max_length=80)
    quantidade: float = 1.0
    ordem: int | None = None
    servico_mestre_id: uuid.UUID | None = None


class RdoKitFusaoServicoRead(BaseModel):
    """Leitura de serviço LPU componente de kit de fusão."""

    id: uuid.UUID
    servico_lpu: str
    quantidade: float
    ordem: int
    servico_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoKitFusaoRead(BaseModel):
    """Kit de fusão completo com materiais e serviços."""

    id: uuid.UUID
    elemento: str
    categoria: str
    servico_lpu: str | None = None
    qtd_servico: float
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitFusaoMaterialRead] = Field(default_factory=list)
    servicos: list[RdoKitFusaoServicoRead] = Field(default_factory=list)


class RdoKitFusaoCreate(BaseModel):
    """Payload de criação de kit de fusão."""

    elemento: str = Field(min_length=1, max_length=120)
    categoria: str = Field(default="CTO", min_length=1, max_length=60)
    servico_lpu: str | None = Field(default=None, max_length=80)
    qtd_servico: float = 1.0
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitFusaoMaterialInput] = Field(default_factory=list)
    servicos: list[RdoKitFusaoServicoInput] = Field(default_factory=list)


class RdoKitFusaoUpdate(BaseModel):
    """Payload de atualização parcial de kit de fusão."""

    elemento: str | None = Field(default=None, min_length=1, max_length=120)
    categoria: str | None = Field(default=None, min_length=1, max_length=60)
    servico_lpu: str | None = Field(default=None, max_length=80)
    qtd_servico: float | None = None
    ativo: bool | None = None
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitFusaoMaterialInput] | None = None
    servicos: list[RdoKitFusaoServicoInput] | None = None


# --- Kits Lançamento ---


class RdoKitLancamentoMaterialInput(BaseModel):
    """Material componente de um kit de lançamento (com flag considera_vao)."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    quantidade: float = 1.0
    ordem: int | None = None
    considera_vao: bool = True
    material_mestre_id: uuid.UUID | None = None


class RdoKitLancamentoMaterialRead(BaseModel):
    """Leitura de material componente de kit de lançamento."""

    id: uuid.UUID
    codigo_sap: str
    quantidade: float
    ordem: int
    considera_vao: bool = True
    material_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoKitLancamentoServicoInput(BaseModel):
    """Serviço LPU componente de um kit de lançamento (com flag considera_vao)."""

    servico_lpu: str = Field(min_length=1, max_length=80)
    quantidade: float = 1.0
    ordem: int | None = None
    considera_vao: bool = True
    servico_mestre_id: uuid.UUID | None = None


class RdoKitLancamentoServicoRead(BaseModel):
    """Leitura de serviço LPU componente de kit de lançamento."""

    id: uuid.UUID
    servico_lpu: str
    quantidade: float
    ordem: int
    considera_vao: bool = True
    servico_mestre_id: uuid.UUID | None = None
    descricao: str | None = None
    unidade: str | None = None


class RdoKitLancamentoRead(BaseModel):
    """Kit de lançamento completo com vao_metros, materiais e serviços."""

    id: uuid.UUID
    elemento: str
    categoria: str
    vao_metros: float
    servico_lpu: str | None = None
    qtd_servico: float
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitLancamentoMaterialRead] = Field(default_factory=list)
    servicos: list[RdoKitLancamentoServicoRead] = Field(default_factory=list)


class RdoKitLancamentoCreate(BaseModel):
    """Payload de criação de kit de lançamento."""

    elemento: str = Field(min_length=1, max_length=120)
    categoria: str = Field(default="CABO", min_length=1, max_length=60)
    vao_metros: float = 40.0
    servico_lpu: str | None = Field(default=None, max_length=80)
    qtd_servico: float = 1.0
    ativo: bool = True
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitLancamentoMaterialInput] = Field(default_factory=list)
    servicos: list[RdoKitLancamentoServicoInput] = Field(default_factory=list)


class RdoKitLancamentoUpdate(BaseModel):
    """Payload de atualização parcial de kit de lançamento."""

    elemento: str | None = Field(default=None, min_length=1, max_length=120)
    categoria: str | None = Field(default=None, min_length=1, max_length=60)
    vao_metros: float | None = None
    servico_lpu: str | None = Field(default=None, max_length=80)
    qtd_servico: float | None = None
    ativo: bool | None = None
    servico_mestre_id: uuid.UUID | None = None
    materiais: list[RdoKitLancamentoMaterialInput] | None = None
    servicos: list[RdoKitLancamentoServicoInput] | None = None


# --- Usuários (Equipe Interna) ---


class RdoUsuarioRead(BaseModel):
    """Usuário interno (staff) do módulo RDO."""

    id: uuid.UUID
    user_id: uuid.UUID
    person_id: uuid.UUID | None = None
    nome: str
    email: str
    login_alias: str | None = None
    apelido_rdo: str | None = None
    perfil: str
    ativo: bool = True
    workspace_role: str | None = None
    allowed_modules: list[str] | None = None


class RdoUsuarioCreate(BaseModel):
    """Payload de criação de usuário interno RDO (admin, encarregado ou operador)."""

    nome: str = Field(min_length=2, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    senha: str = Field(min_length=4, max_length=255)
    perfil: str = Field(default="operador", min_length=1, max_length=30)
    login_alias: str | None = Field(default=None, max_length=160)
    apelido_rdo: str | None = Field(default=None, max_length=180)
    ativo: bool = True


class RdoUsuarioUpdate(BaseModel):
    """Payload de atualização parcial de usuário interno RDO."""

    nome: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    nova_senha: str | None = Field(default=None, max_length=255)
    perfil: str | None = Field(default=None, max_length=30)
    login_alias: str | None = Field(default=None, max_length=160)
    apelido_rdo: str | None = Field(default=None, max_length=180)
    ativo: bool | None = None


# =============================================================================
# Onda 3 — RDO Mensal, Diário, Exportação Excel e CGM (Painel + Documentos Fiscais)
# =============================================================================


class RdoMensalCreate(BaseModel):
    """Payload de criação de competência mensal (ano/mês) para uma obra."""

    ano: int = Field(ge=1990, le=2100)
    mes: int = Field(ge=1, le=12)
    ticket: str | None = Field(default=None, max_length=120)


class RdoMensalRead(BaseModel):
    """Leitura de competência mensal de RDO."""

    id: uuid.UUID
    obra_id: uuid.UUID
    ano: int
    mes: int
    ticket: str | None = None
    total_diarios: int = 0


class RdoDiasComRegistroRead(BaseModel):
    """Dias da obra com lançamento, evidência ativa ou marcados sem produção."""

    datas: list[str] = Field(default_factory=list)


class RdoDiarioListItem(BaseModel):
    """Resumo operacional de um RDO diário para listagem por obra/mês."""

    id: uuid.UUID
    obra_id: uuid.UUID
    rdo_mensal_id: uuid.UUID | None = None
    data: str
    dia: int | None = None
    sem_producao: bool = False
    motivo_sem_producao: str | None = None
    observacoes: str | None = None
    total_trechos_lancamento: int = 0
    total_trechos_fusao: int = 0
    total_fusoes: float = 0.0
    total_metros_lancamento: float = 0.0
    total_evidencias: int = 0


class RdoValorItemRead(BaseModel):
    """Item de serviço ou material em um RDO diário."""

    id: uuid.UUID | None = None
    secao: str
    codigo: str
    descricao: str
    unidade: str
    quantidade: float = 0.0
    excel_row: int = 0
    col_qtd: str = ""
    servico_mestre_id: uuid.UUID | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoMaterialValorItemRead(RdoValorItemRead):
    """Item de material no RDO diário enriquecido com saldo CGM e alerta de déficit."""

    saldo_cgm: float = 0.0
    deficitario: bool = False


class RdoTrechoItemRead(BaseModel):
    """Trecho de lançamento de cabo ou caixa de fusão em um RDO diário."""

    id: uuid.UUID
    secao: str
    ordem_item: int
    excel_row: int
    col_lado: str
    prestador_profile_id: uuid.UUID | None = None
    lote_cabo_id: uuid.UUID | None = None
    projeto_elemento_id: uuid.UUID | None = None
    lote: str | None = None
    bobina: str | None = None
    metro_inicio: float = 0.0
    metro_fim: float = 0.0
    cx_de: str | None = None
    cx_de_num: str | None = None
    cx_ate: str | None = None
    cx_ate_num: str | None = None
    quantidade: float = 0.0
    caixa: str | None = None


class RdoEvidenciaResumoRead(BaseModel):
    """Resumo de evidência fotográfica associada ao RDO diário."""

    id: uuid.UUID
    secao: str
    arquivo_nome: str
    stored_file_id: uuid.UUID | None = None
    media_url: str | None = None
    thumb_url: str | None = None
    storage_tier: str | None = None
    elemento: str | None = None
    nome_elemento: str | None = None
    lote: str | None = None
    funcao_bobina: str | None = None
    metro: float | None = None
    qtd_fusoes: int | None = None
    mensagem: str | None = None
    legenda: str | None = None
    data_msg: str | None = None
    hora_msg: str | None = None
    remetente: str | None = None
    incluir_relatorio: bool = True
    posicao: int | None = None
    origem: str | None = None
    prestador_profile_id: uuid.UUID | None = None
    lote_cabo_id: uuid.UUID | None = None
    tipo_cabo_id: uuid.UUID | None = None
    tipo_cabo_nome: str | None = None
    lote_metro_inicio: float | None = None
    lote_metro_fim: float | None = None


class RdoDiarioResumo(BaseModel):
    """Totais consolidados do RDO diário."""

    total_trechos_lancamento: int = 0
    total_trechos_fusao: int = 0
    total_metros_lancamento: float = 0.0
    total_fusoes: float = 0.0
    total_evidencias_lancamento: int = 0
    total_evidencias_fusao: int = 0
    total_evidencias: int = 0
    materiais_deficitarios: int = 0


class RdoDiarioDetailRead(BaseModel):
    """Payload completo do RDO diário (cabeçalho, grades, materiais com saldo CGM, trechos, evidências e resumo)."""

    id: uuid.UUID | None = None
    obra_id: uuid.UUID
    rdo_mensal_id: uuid.UUID | None = None
    data: str
    dia: int
    sem_producao: bool = False
    motivo_sem_producao: str | None = None
    observacoes: str | None = None
    valores_lancamento: list[RdoValorItemRead] = Field(default_factory=list)
    valores_fusao: list[RdoValorItemRead] = Field(default_factory=list)
    materiais_lancamento: list[RdoMaterialValorItemRead] = Field(default_factory=list)
    materiais_fusao: list[RdoMaterialValorItemRead] = Field(default_factory=list)
    trechos_lancamento: list[RdoTrechoItemRead] = Field(default_factory=list)
    trechos_fusao: list[RdoTrechoItemRead] = Field(default_factory=list)
    evidencias_lancamento: list[RdoEvidenciaResumoRead] = Field(default_factory=list)
    evidencias_fusao: list[RdoEvidenciaResumoRead] = Field(default_factory=list)
    resumo: RdoDiarioResumo


class RdoValorInput(BaseModel):
    """Linha de serviço ou material enviada ao salvar um RDO diário."""

    secao: str = Field(min_length=1, max_length=60)
    codigo: str | None = Field(default=None, max_length=80)
    descricao: str | None = Field(default=None, max_length=500)
    unidade: str | None = Field(default=None, max_length=30)
    quantidade: float = 0.0
    excel_row: int = 0
    col_qtd: str = Field(default="", max_length=20)
    servico_mestre_id: uuid.UUID | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoTrechoInput(BaseModel):
    """Linha de trecho de lançamento ou fusão enviada ao salvar um RDO diário."""

    secao: str = Field(min_length=1, max_length=60)
    ordem_item: int | None = None
    excel_row: int | None = None
    col_lado: str | None = Field(default=None, max_length=20)
    prestador_profile_id: uuid.UUID | None = None
    lote_cabo_id: uuid.UUID | None = None
    projeto_elemento_id: uuid.UUID | None = None
    lote: str | None = Field(default=None, max_length=120)
    bobina: str | None = Field(default=None, max_length=120)
    metro_inicio: float = 0.0
    metro_fim: float = 0.0
    cx_de: str | None = Field(default=None, max_length=120)
    cx_de_num: str | None = Field(default=None, max_length=60)
    cx_ate: str | None = Field(default=None, max_length=120)
    cx_ate_num: str | None = Field(default=None, max_length=60)
    quantidade: float | None = None
    caixa: str | None = Field(default=None, max_length=160)


class RdoDiarioUpsertRequest(BaseModel):
    """Payload de gravação completa/parcial do RDO diário com reconciliação in-place."""

    sem_producao: bool = False
    motivo_sem_producao: str | None = None
    observacoes: str | None = None
    valores: list[RdoValorInput] | None = None
    trechos: list[RdoTrechoInput] | None = None
    recalcular_kits: bool = False


# --- CGM (Painel de Materiais, Parse NF-e/DANFE, Documentos Fiscais e Movimentações) ---


class RdoPainelItemRead(BaseModel):
    """Item do painel CGM com entradas, transferências, devoluções, aplicado e saldo atual."""

    id: uuid.UUID
    obra_id: uuid.UUID
    excel_row: int
    codigo_sap: str
    descricao: str
    unidade: str = "UND"
    orcado: float = 0.0
    e1: float = 0.0
    e2: float = 0.0
    e3: float = 0.0
    e4: float = 0.0
    e_total: float = 0.0
    t_sai1: float = 0.0
    t_sai2: float = 0.0
    t_ent1: float = 0.0
    t_ent2: float = 0.0
    dev: float = 0.0
    aplicado: float = 0.0
    saldo_atual: float = 0.0
    deficitario: bool = False
    observacao: str | None = None
    material_mestre_id: uuid.UUID | None = None


class RdoPainelItemCreate(BaseModel):
    """Payload de criação de material no painel CGM da obra."""

    codigo_sap: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=500)
    unidade: str = Field(default="UND", max_length=30)
    orcado: float = 0.0
    e1: float = 0.0
    e2: float = 0.0
    e3: float = 0.0
    e4: float = 0.0
    t_sai1: float = 0.0
    t_sai2: float = 0.0
    t_ent1: float = 0.0
    t_ent2: float = 0.0
    dev: float = 0.0
    observacao: str | None = None
    excel_row: int | None = None


class RdoPainelItemUpdate(BaseModel):
    """Payload de atualização parcial de material no painel CGM da obra."""

    codigo_sap: str | None = Field(default=None, min_length=1, max_length=80)
    descricao: str | None = Field(default=None, min_length=1, max_length=500)
    orcado: float | None = None
    e1: float | None = None
    e2: float | None = None
    e3: float | None = None
    e4: float | None = None
    t_sai1: float | None = None
    t_sai2: float | None = None
    t_ent1: float | None = None
    t_ent2: float | None = None
    dev: float | None = None
    observacao: str | None = None


class RdoParsedDocumentoItem(BaseModel):
    """Item extraído de NF-e XML ou DANFE PDF conciliado com o catálogo/painel da obra."""

    item_nf_codigo: str
    item_nf_descricao: str
    item_nf_unidade: str = ""
    item_nf_quantidade: float
    quantidade_lancamento: float
    painel_item_id: uuid.UUID | None = None
    material_mestre_id: uuid.UUID | None = None
    material_sugerido_codigo: str
    material_sugerido_descricao: str
    match_source: str = "novo"
    cadastrar_novo: bool = True
    incluir: bool = True


class RdoParseDocumentoResponse(BaseModel):
    """Resposta do parse de NF-e XML ou DANFE PDF."""

    sucesso: bool = True
    filename: str
    formato: str
    numero_documento: str
    data_documento: str
    emitente: str
    total_itens: int
    itens: list[RdoParsedDocumentoItem] = Field(default_factory=list)


class RdoDocumentoFiscalItemInput(BaseModel):
    """Item de material lançado em um documento fiscal no CGM."""

    painel_item_id: uuid.UUID | None = None
    codigo_sap: str | None = Field(default=None, max_length=80)
    descricao: str | None = Field(default=None, max_length=500)
    unidade: str | None = Field(default=None, max_length=30)
    quantidade: float = Field(gt=0)


class RdoDocumentoFiscalCreate(BaseModel):
    """Payload de registro de documento fiscal (NF-e/guia) no CGM da obra."""

    numero_documento: str = Field(min_length=1, max_length=160)
    tipo: str = Field(default="E1", min_length=1, max_length=30)
    data_documento: str = Field(min_length=1, max_length=40)
    fornecedor: str | None = Field(default=None, max_length=255)
    observacao: str | None = None
    stored_file_id: uuid.UUID | None = None
    itens: list[RdoDocumentoFiscalItemInput] = Field(min_length=1)


class RdoDocumentoFiscalItemRead(BaseModel):
    """Item movimentado em um documento fiscal do CGM."""

    movimentacao_id: uuid.UUID
    painel_item_id: uuid.UUID
    codigo_sap: str
    material_descricao: str
    quantidade: float


class RdoDocumentoFiscalRead(BaseModel):
    """Documento fiscal registrado no CGM com seus itens movimentados."""

    id: uuid.UUID
    obra_id: uuid.UUID
    numero_documento: str
    tipo: str
    data_documento: str | None = None
    fornecedor: str | None = None
    observacao: str | None = None
    stored_file_id: uuid.UUID | None = None
    total_itens: int = 0
    total_quantidade: float = 0.0
    itens: list[RdoDocumentoFiscalItemRead] = Field(default_factory=list)


class RdoMovimentacaoRead(BaseModel):
    """Leitura de movimentação individual de material no CGM."""

    id: uuid.UUID
    obra_id: uuid.UUID | None = None
    painel_item_id: uuid.UUID
    documento_fiscal_id: uuid.UUID | None = None
    codigo_sap: str
    material_descricao: str
    tipo: str
    quantidade: float
    documento: str
    data_movimentacao: str | None = None
    observacao: str | None = None


# =============================================================================
# Onda 4 — MESA de Conferência, Fotos/Evidências, Prestador, PDFs e Overview ERP
# =============================================================================


class RdoMesaElementoCreate(BaseModel):
    """Payload de criação de elemento de projeto na MESA."""

    codigo: str = Field(min_length=1, max_length=160)
    tipo: str = Field(default="CTO", min_length=1, max_length=30)
    observacao: str | None = None
    qtd_fusoes: int | None = Field(default=None, ge=0)


class RdoMesaElementoUpdate(BaseModel):
    """Payload de atualização parcial de elemento na MESA."""

    codigo: str | None = Field(default=None, min_length=1, max_length=160)
    tipo: str | None = Field(default=None, min_length=1, max_length=30)
    observacao: str | None = None
    qtd_fusoes: int | None = Field(default=None, ge=0)


class RdoMesaElementosLoteRequest(BaseModel):
    """Payload para importação em lote de elementos (`CODIGO;FUSOES` ou TAB)."""

    texto: str = Field(min_length=1)
    tipo: str = Field(default="CTO", min_length=1, max_length=30)
    observacao: str | None = None
    ignorar_duplicados: bool = True


class RdoMesaElementoAprovarRequest(BaseModel):
    """Payload opcional para aprovação (ou marcação como faturado/conciliado)."""

    status: str = Field(default="aprovado", min_length=1, max_length=30)


class RdoMesaElementoReprovarRequest(BaseModel):
    """Payload para reprovação de elemento na MESA com motivo obrigatório."""

    motivo: str = Field(min_length=1, max_length=1000)
    tipo_pendencia: str = Field(default="RECUSADO", min_length=1, max_length=40)


class RdoEvidenciaUpdateRequest(BaseModel):
    """Payload de atualização parcial de evidência fotográfica (Staff)."""

    secao: str | None = Field(default=None, max_length=30)
    elemento: str | None = Field(default=None, max_length=120)
    nome_elemento: str | None = Field(default=None, max_length=160)
    lote: str | None = Field(default=None, max_length=120)
    funcao_bobina: str | None = Field(default=None, max_length=60)
    metro: float | None = None
    qtd_fusoes: int | None = Field(default=None, ge=0)
    mensagem: str | None = None
    incluir_relatorio: bool | None = None
    excluida: bool | None = None
    data_msg: str | None = Field(default=None, max_length=20)
    hora_msg: str | None = Field(default=None, max_length=20)
    prestador_profile_id: uuid.UUID | None = None
    tipo_cabo_id: uuid.UUID | None = None
    posicao: int | None = None


class RdoFotosLoteRequest(BaseModel):
    """Payload de atualização em lote de evidências fotográficas."""

    ids: list[uuid.UUID] = Field(min_length=1)
    secao: str | None = Field(default=None, max_length=30)
    elemento: str | None = Field(default=None, max_length=120)
    nome_elemento: str | None = Field(default=None, max_length=160)
    incluir_relatorio: bool | None = None
    excluida: bool | None = None
    prestador_profile_id: uuid.UUID | None = None


class RdoFotosAutoOrganizarRequest(BaseModel):
    """Payload para auto-organização de fotos (CEOLR -> CEOSP -> CTO preservando `/`)."""

    data: str | None = Field(default=None, max_length=20)
    rdo_mensal_id: uuid.UUID | None = None
    secao: str | None = Field(default="fusao", max_length=30)


class RdoFotosReordenarRequest(BaseModel):
    """Payload de reordenação manual in-place de evidências fotográficas (posicao 1..N)."""

    evidencia_ids: list[uuid.UUID] = Field(min_length=1)


class RdoRelatorioFotograficoPreviaRequest(BaseModel):
    """Filtros em 2 níveis para cálculo ao vivo de prévia do Relatório Fotográfico."""

    modo_periodo: str = Field(default="mes", max_length=30)
    ano: int | None = Field(default=None, ge=2000, le=2100)
    mes: int | None = Field(default=None, ge=1, le=12)
    rdo_mensal_id: uuid.UUID | None = None
    data_inicio: str | None = Field(default=None, max_length=20)
    data_fim: str | None = Field(default=None, max_length=20)
    prestador_id: str | None = Field(default=None, max_length=80)
    secao: str | None = Field(default=None, max_length=30)
    grupos_tipo: list[str] = Field(default_factory=list)
    subtipos: list[str] = Field(default_factory=list)
    elementos: list[str] = Field(default_factory=list)
    incluir_ocultas: bool = False


class RdoRelatorioFotograficoPdfRequest(RdoRelatorioFotograficoPreviaRequest):
    """Parâmetros completos de filtros e layout para geração do PDF Fotográfico."""

    fotos_por_pagina: int = Field(default=4)
    ordenacao: str = Field(default="data_asc", max_length=30)
    mostrar_prestador: bool = True
    mostrar_legenda: bool = True


class RdoSincronizarWhatsappRequest(BaseModel):
    """Parâmetros opcionais da sincronização somente-leitura do WhatsApp local."""

    data_inicio: str | None = Field(default=None, max_length=20)
    data_fim: str | None = Field(default=None, max_length=20)
    limit: int = Field(default=200, ge=1, le=1000)


class RdoPrestadorEvidenciaUpdateRequest(BaseModel):
    """Payload de atualização owner-only de evidência pelo prestador."""

    elemento: str | None = Field(default=None, max_length=120)
    nome_elemento: str | None = Field(default=None, max_length=160)
    lote: str | None = Field(default=None, max_length=120)
    funcao_bobina: str | None = Field(default=None, max_length=60)
    metro: float | None = None
    qtd_fusoes: int | None = Field(default=None, ge=0)
    mensagem: str | None = None
