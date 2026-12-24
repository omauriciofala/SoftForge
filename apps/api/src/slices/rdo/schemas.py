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
