from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from src.core.text import normalize_uppercase_text

_PERSON_SCHEMA_UPPER_LIMITS: dict[str, int] = {
    "name": 255,
    "profile_name": 255,
    "mother_name": 255,
    "father_name": 255,
    "place_of_birth": 120,
    "pj_cnae": 160,
    "pf_rg": 30,
    "pj_state_number": 40,
    "pj_city_number": 40,
    "addr_street": 255,
    "addr_number": 40,
    "addr_complement": 255,
    "addr_neighborhood": 120,
    "addr_city": 120,
    "addr_state": 10,
}

_PERSON_UPPER_FIELDS = tuple(_PERSON_SCHEMA_UPPER_LIMITS.keys())

ALLOWED_INVITE_ROLES: tuple[str, ...] = (
    "customer",
    "supplier",
    "employee",
    "outsourced",
    "seller",
    "driver",
    "carrier",
    "requester",
    "contact",
)


def is_valid_cpf(raw: str | None) -> bool:
    """Valida CPF com 11 dígitos, rejeitando sequências repetidas e checando DVs."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    d1 = (sum(int(digits[i]) * (10 - i) for i in range(9)) * 10) % 11 % 10
    d2 = (sum(int(digits[i]) * (11 - i) for i in range(10)) * 10) % 11 % 10
    return int(digits[9]) == d1 and int(digits[10]) == d2


def is_valid_cnpj(raw: str | None) -> bool:
    """Valida CNPJ com 14 dígitos, rejeitando sequências repetidas e checando DVs."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) != 14 or len(set(digits)) == 1:
        return False
    w1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    r1 = sum(int(digits[i]) * w1[i] for i in range(12)) % 11
    d1 = 0 if r1 < 2 else 11 - r1
    w2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    r2 = sum(int(digits[i]) * w2[i] for i in range(13)) % 11
    d2 = 0 if r2 < 2 else 11 - r2
    return int(digits[12]) == d1 and int(digits[13]) == d2


def is_valid_cpf_cnpj(raw: str | None) -> bool:
    """Valida CPF (11 dígitos) ou CNPJ (14 dígitos) com dígitos verificadores."""
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) == 11:
        return is_valid_cpf(digits)
    if len(digits) == 14:
        return is_valid_cnpj(digits)
    return False


class PessoasGroupSummary(BaseModel):
    id: uuid.UUID
    name: str
    color: str = "#206bc4"


class PessoasOrganizationContactRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    phone: str | None = None
    channel: str
    wa_identity: str
    person_id: uuid.UUID | None = None


class PessoasGroupCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=255)
    color: str = Field(default="#206bc4", max_length=24)
    status: bool = True

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = normalize_uppercase_text(value, max_len=160)
        if not normalized:
            raise ValueError("Informe o nome do grupo.")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return normalize_uppercase_text(value, max_len=255)


class PessoasGroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=255)
    color: str | None = Field(default=None, max_length=24)
    status: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_uppercase_text(value, max_len=160)
        if not normalized:
            raise ValueError("Informe o nome do grupo.")
        return normalized

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return normalize_uppercase_text(value, max_len=255)


class PessoasGroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None = None
    color: str
    status: bool
    members_count: int = 0
    is_trashed: bool = False
    deleted_at: datetime | None = None
    deleted_by_name: str | None = None
    created_at: datetime
    updated_at: datetime


class PessoasPersonCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    profile_name: str | None = Field(default=None, max_length=255)
    doc_num: str | None = Field(default=None, max_length=30)
    person_type: str | None = Field(default=None, max_length=10)
    status: str = Field(default="active", max_length=20)
    register_date: date | None = None

    # PF
    pf_rg: str | None = Field(default=None, max_length=30)
    pf_birth_date: date | None = None
    pf_gender: str | None = Field(default=None, max_length=40)
    mother_name: str | None = Field(default=None, max_length=255)
    father_name: str | None = Field(default=None, max_length=255)
    place_of_birth: str | None = Field(default=None, max_length=120)
    education_level: str | None = Field(default=None, max_length=80)
    marital_status: str | None = Field(default=None, max_length=60)

    # PJ
    pj_state_number: str | None = Field(default=None, max_length=40)
    pj_city_number: str | None = Field(default=None, max_length=40)
    pj_foundation_date: date | None = None
    pj_cnae: str | None = Field(default=None, max_length=160)

    # Contatos
    ct_main_email: str | None = Field(default=None, max_length=255)
    ct_website_url: str | None = Field(default=None, max_length=255)
    ct_mobile_phone: str | None = Field(default=None, max_length=40)
    ct_whatsapp_phone: str | None = Field(default=None, max_length=40)
    ct_landline_phone: str | None = Field(default=None, max_length=40)

    # Endereço
    addr_postcode: str | None = Field(default=None, max_length=20)
    addr_street: str | None = Field(default=None, max_length=255)
    addr_number: str | None = Field(default=None, max_length=40)
    addr_complement: str | None = Field(default=None, max_length=255)
    addr_neighborhood: str | None = Field(default=None, max_length=120)
    addr_city: str | None = Field(default=None, max_length=120)
    addr_state: str | None = Field(default=None, max_length=10)
    addr_ibge_code: str | None = Field(default=None, max_length=20)

    # 10 Papéis
    is_customer: bool = False
    is_supplier: bool = False
    is_employee: bool = False
    is_outsourced: bool = False
    is_seller: bool = False
    is_driver: bool = False
    is_carrier: bool = False
    is_requester: bool = False
    is_user: bool = False
    is_contact: bool = False

    notes: str | None = None
    group_ids: list[uuid.UUID] = Field(default_factory=list)
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)

    @field_validator(*_PERSON_UPPER_FIELDS)
    @classmethod
    def normalize_upper_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        field_name = info.field_name or ""
        max_len = _PERSON_SCHEMA_UPPER_LIMITS.get(field_name, 255)
        normalized = normalize_uppercase_text(value, max_len=max_len)
        if field_name == "name":
            if not normalized:
                raise ValueError("Informe o nome da pessoa.")
            return normalized
        return normalized

    @field_validator("ct_main_email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()[:255]
        return cleaned or None


class PessoasPersonUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    profile_name: str | None = Field(default=None, max_length=255)
    doc_num: str | None = Field(default=None, max_length=30)
    person_type: str | None = Field(default=None, max_length=10)
    status: str | None = Field(default=None, max_length=20)
    register_date: date | None = None

    # PF
    pf_rg: str | None = Field(default=None, max_length=30)
    pf_birth_date: date | None = None
    pf_gender: str | None = Field(default=None, max_length=40)
    mother_name: str | None = Field(default=None, max_length=255)
    father_name: str | None = Field(default=None, max_length=255)
    place_of_birth: str | None = Field(default=None, max_length=120)
    education_level: str | None = Field(default=None, max_length=80)
    marital_status: str | None = Field(default=None, max_length=60)

    # PJ
    pj_state_number: str | None = Field(default=None, max_length=40)
    pj_city_number: str | None = Field(default=None, max_length=40)
    pj_foundation_date: date | None = None
    pj_cnae: str | None = Field(default=None, max_length=160)

    # Contatos
    ct_main_email: str | None = Field(default=None, max_length=255)
    ct_website_url: str | None = Field(default=None, max_length=255)
    ct_mobile_phone: str | None = Field(default=None, max_length=40)
    ct_whatsapp_phone: str | None = Field(default=None, max_length=40)
    ct_landline_phone: str | None = Field(default=None, max_length=40)

    # Endereço
    addr_postcode: str | None = Field(default=None, max_length=20)
    addr_street: str | None = Field(default=None, max_length=255)
    addr_number: str | None = Field(default=None, max_length=40)
    addr_complement: str | None = Field(default=None, max_length=255)
    addr_neighborhood: str | None = Field(default=None, max_length=120)
    addr_city: str | None = Field(default=None, max_length=120)
    addr_state: str | None = Field(default=None, max_length=10)
    addr_ibge_code: str | None = Field(default=None, max_length=20)

    # 10 Papéis
    is_customer: bool | None = None
    is_supplier: bool | None = None
    is_employee: bool | None = None
    is_outsourced: bool | None = None
    is_seller: bool | None = None
    is_driver: bool | None = None
    is_carrier: bool | None = None
    is_requester: bool | None = None
    is_user: bool | None = None
    is_contact: bool | None = None

    notes: str | None = None
    group_ids: list[uuid.UUID] | None = None
    legacy_id: int | None = None
    legacy_uuid: str | None = Field(default=None, max_length=36)

    @field_validator(*_PERSON_UPPER_FIELDS)
    @classmethod
    def normalize_upper_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        field_name = info.field_name or ""
        max_len = _PERSON_SCHEMA_UPPER_LIMITS.get(field_name, 255)
        normalized = normalize_uppercase_text(value, max_len=max_len)
        if field_name == "name":
            if not normalized:
                raise ValueError("Informe o nome da pessoa.")
            return normalized
        return normalized

    @field_validator("ct_main_email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()[:255]
        return cleaned or None


class PessoasPersonRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    code: int
    name: str
    slug: str = ""
    profile_name: str | None = None
    doc_num: str | None = None
    person_type: str
    status: str
    register_date: date

    # PF
    pf_rg: str | None = None
    pf_birth_date: date | None = None
    pf_gender: str | None = None
    mother_name: str | None = None
    father_name: str | None = None
    place_of_birth: str | None = None
    education_level: str | None = None
    marital_status: str | None = None

    # PJ
    pj_state_number: str | None = None
    pj_city_number: str | None = None
    pj_foundation_date: date | None = None
    pj_cnae: str | None = None

    # Contatos
    ct_main_email: str | None = None
    ct_website_url: str | None = None
    ct_mobile_phone: str | None = None
    ct_whatsapp_phone: str | None = None
    ct_landline_phone: str | None = None

    # Endereço
    addr_postcode: str | None = None
    addr_street: str | None = None
    addr_number: str | None = None
    addr_complement: str | None = None
    addr_neighborhood: str | None = None
    addr_city: str | None = None
    addr_state: str | None = None
    addr_ibge_code: str | None = None

    # 10 Papéis
    is_customer: bool = False
    is_supplier: bool = False
    is_employee: bool = False
    is_outsourced: bool = False
    is_seller: bool = False
    is_driver: bool = False
    is_carrier: bool = False
    is_requester: bool = False
    is_user: bool = False
    is_contact: bool = False

    notes: str | None = None

    # Integrações
    user_id: uuid.UUID | None = None
    user_email: str | None = None
    workspace_role: str | None = None
    custom_role_key: str | None = None
    workspace_role_label: str | None = None
    access_suspended: bool = False
    financas_party_id: uuid.UUID | None = None
    whatsapp_contact_id: uuid.UUID | None = None
    whatsapp_contact_name: str | None = None
    organization_contacts: list[PessoasOrganizationContactRef] = Field(default_factory=list)
    financial_entries_count: int = 0
    documents_count: int = 0
    groups: list[PessoasGroupSummary] = Field(default_factory=list)
    group_ids: list[uuid.UUID] = Field(default_factory=list)

    # Lixeira
    is_trashed: bool = False
    deleted_at: datetime | None = None
    deleted_by_name: str | None = None

    # Legado
    legacy_id: int | None = None
    legacy_uuid: str | None = None

    created_at: datetime
    updated_at: datetime


class PessoasOverviewKPIs(BaseModel):
    total_active: int = 0
    total_trashed: int = 0
    pf_count: int = 0
    pj_count: int = 0
    nd_count: int = 0
    customers_count: int = 0
    suppliers_count: int = 0
    employees_count: int = 0
    users_count: int = 0
    contacts_count: int = 0
    groups_count: int = 0
    whatsapp_linked_count: int = 0
    financas_linked_count: int = 0


class PessoasBootstrapResponse(BaseModel):
    kpis: PessoasOverviewKPIs
    persons: list[PessoasPersonRead]
    groups: list[PessoasGroupRead]
    education_levels: list[str]
    marital_statuses: list[str]


class PessoasDependencyItem(BaseModel):
    key: str
    label: str
    count: int


class PessoasDependenciesResponse(BaseModel):
    person_id: uuid.UUID
    person_name: str
    can_hard_delete: bool
    restrictions: list[str] = Field(default_factory=list)
    movable_resources: list[PessoasDependencyItem] = Field(default_factory=list)


class PessoasMoveRequest(BaseModel):
    target_person_id: uuid.UUID
    move_keys: list[str] = Field(
        default_factory=lambda: ["financas_entries", "whatsapp_contact", "groups", "roles"]
    )
    trash_source: bool = True


class PessoasMoveResponse(BaseModel):
    source_person_id: uuid.UUID
    target_person_id: uuid.UUID
    moved_financial_entries: int = 0
    moved_groups: int = 0
    moved_whatsapp_link: bool = False
    merged_roles: bool = False
    source_trashed: bool = False


class PessoasInviteCreate(BaseModel):
    default_role: str = Field(default="customer", max_length=40)
    roles: list[str] | None = None
    expires_in_hours: Literal[24, 48, 168] = 24
    conversa_contact_id: uuid.UUID | None = None
    invite_mode: Literal["basic_person"] = "basic_person"
    note: str | None = Field(default=None, max_length=255)


class PessoasInviteRead(BaseModel):
    id: uuid.UUID
    token: str
    default_role: str
    roles: list[str] = Field(default_factory=list)
    invite_mode: str = "basic_person"
    status: Literal["pending", "used", "expired", "revoked"] = "pending"
    expires_at: datetime
    registration_path: str
    conversa_contact_id: uuid.UUID | None = None
    conversa_contact_name: str | None = None
    person_id: uuid.UUID | None = None
    person_name: str | None = None
    note: str | None = None
    created_by_name: str | None = None
    used_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_by_name: str | None = None
    created_at: datetime | None = None


class PessoasPublicInviteInfo(BaseModel):
    token: str
    workspace_name: str
    default_role: str
    roles: list[str] = Field(default_factory=list)
    invite_mode: str = "basic_person"
    expires_at: datetime
    prefill_name: str | None = None
    prefill_phone: str | None = None
    education_levels: list[str]
    marital_statuses: list[str]


class PessoasPublicRegistrationPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    profile_name: str | None = Field(default=None, max_length=255)
    doc_num: str = Field(..., min_length=11, max_length=32)
    person_type: str | None = Field(default=None, max_length=8)

    # PF
    pf_rg: str | None = Field(default=None, max_length=40)
    pf_birth_date: date | None = None
    pf_gender: str | None = Field(default=None, max_length=32)
    mother_name: str | None = Field(default=None, max_length=255)
    father_name: str | None = Field(default=None, max_length=255)
    place_of_birth: str | None = Field(default=None, max_length=120)
    education_level: str | None = Field(default=None, max_length=80)
    marital_status: str | None = Field(default=None, max_length=60)

    # PJ
    pj_state_number: str | None = Field(default=None, max_length=40)
    pj_city_number: str | None = Field(default=None, max_length=40)
    pj_foundation_date: date | None = None
    pj_cnae: str | None = Field(default=None, max_length=160)

    # Contato
    ct_main_email: str = Field(..., min_length=5, max_length=255)
    ct_website_url: str | None = Field(default=None, max_length=255)
    ct_mobile_phone: str | None = Field(default=None, max_length=40)
    ct_whatsapp_phone: str | None = Field(default=None, max_length=40)
    ct_landline_phone: str | None = Field(default=None, max_length=40)

    # Endereço
    addr_postcode: str | None = Field(default=None, max_length=20)
    addr_street: str | None = Field(default=None, max_length=255)
    addr_number: str | None = Field(default=None, max_length=40)
    addr_complement: str | None = Field(default=None, max_length=160)
    addr_neighborhood: str | None = Field(default=None, max_length=120)
    addr_city: str | None = Field(default=None, max_length=120)
    addr_state: str | None = Field(default=None, max_length=8)
    addr_ibge_code: str | None = Field(default=None, max_length=20)

    @field_validator(*_PERSON_UPPER_FIELDS)
    @classmethod
    def normalize_upper_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        field_name = info.field_name or ""
        max_len = _PERSON_SCHEMA_UPPER_LIMITS.get(field_name, 255)
        if field_name == "addr_complement":
            max_len = 160
        elif field_name == "addr_state":
            max_len = 8
        normalized = normalize_uppercase_text(value, max_len=max_len)
        if field_name == "name":
            if not normalized:
                raise ValueError("Informe o nome completo ou razão social.")
            return normalized
        return normalized

    @field_validator("doc_num")
    @classmethod
    def validate_doc_num(cls, value: str) -> str:
        digits = re.sub(r"\D+", "", value or "")
        if not is_valid_cpf_cnpj(digits):
            raise ValueError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.")
        return digits

    @field_validator("ct_main_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        clean = (value or "").strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", clean):
            raise ValueError("Informe um e-mail principal válido.")
        return clean


class PessoasPublicRegistrationResponse(BaseModel):
    status: str = "registered"
    person_id: uuid.UUID
    name: str
    person_type: str
    doc_num: str


class PessoasMyAddressRead(BaseModel):
    person_id: uuid.UUID
    person_code: int
    person_name: str
    workspace_id: uuid.UUID
    can_open_in_pessoas: bool
    addr_postcode: str | None = None
    addr_street: str | None = None
    addr_number: str | None = None
    addr_complement: str | None = None
    addr_neighborhood: str | None = None
    addr_city: str | None = None
    addr_state: str | None = None
    addr_ibge_code: str | None = None


class PessoasMyAddressUpdate(BaseModel):
    addr_postcode: str | None = Field(default=None, max_length=20)
    addr_street: str | None = Field(default=None, max_length=255)
    addr_number: str | None = Field(default=None, max_length=40)
    addr_complement: str | None = Field(default=None, max_length=255)
    addr_neighborhood: str | None = Field(default=None, max_length=120)
    addr_city: str | None = Field(default=None, max_length=120)
    addr_state: str | None = Field(default=None, max_length=10)
    addr_ibge_code: str | None = Field(default=None, max_length=20)

    @field_validator(
        "addr_street",
        "addr_number",
        "addr_complement",
        "addr_neighborhood",
        "addr_city",
        "addr_state",
    )
    @classmethod
    def normalize_address_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        field_name = info.field_name or ""
        max_len = 2 if field_name == "addr_state" else _PERSON_SCHEMA_UPPER_LIMITS.get(field_name, 255)
        return normalize_uppercase_text(value, max_len=max_len)


PixKeyTypeLiteral = Literal["cpf", "cnpj", "email", "phone", "random"]
BankAccountTypeLiteral = Literal["checking", "savings", "payment"]


class PessoasFinancialAccountCreate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    pix_key_type: PixKeyTypeLiteral | None = None
    pix_key: str | None = Field(default=None, max_length=180)
    bank_code: str | None = Field(default=None, max_length=20)
    bank_name: str | None = Field(default=None, max_length=120)
    agency: str | None = Field(default=None, max_length=30)
    account_number: str | None = Field(default=None, max_length=40)
    account_type: BankAccountTypeLiteral | None = None
    holder_name: str | None = Field(default=None, max_length=160)
    holder_document: str | None = Field(default=None, max_length=30)
    is_default: bool = False
    notes: str | None = None

    @field_validator("label", "bank_name", "holder_name")
    @classmethod
    def normalize_upper_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        max_len = 160 if info.field_name == "holder_name" else 120
        return normalize_uppercase_text(value, max_len=max_len)

    @model_validator(mode="after")
    def validate_pix_or_bank(self) -> PessoasFinancialAccountCreate:
        has_pix = bool((self.pix_key or "").strip())
        has_bank = bool((self.bank_name or "").strip() and (self.account_number or "").strip())
        if not has_pix and not has_bank:
            raise ValueError("Informe uma Chave PIX ou Banco e Número da Conta.")
        return self


class PessoasFinancialAccountUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    pix_key_type: PixKeyTypeLiteral | None = None
    pix_key: str | None = Field(default=None, max_length=180)
    bank_code: str | None = Field(default=None, max_length=20)
    bank_name: str | None = Field(default=None, max_length=120)
    agency: str | None = Field(default=None, max_length=30)
    account_number: str | None = Field(default=None, max_length=40)
    account_type: BankAccountTypeLiteral | None = None
    holder_name: str | None = Field(default=None, max_length=160)
    holder_document: str | None = Field(default=None, max_length=30)
    is_default: bool | None = None
    notes: str | None = None

    @field_validator("label", "bank_name", "holder_name")
    @classmethod
    def normalize_upper_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        max_len = 160 if info.field_name == "holder_name" else 120
        return normalize_uppercase_text(value, max_len=max_len)


class PessoasFinancialAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    person_id: uuid.UUID
    label: str | None = None
    pix_key_type: str | None = None
    pix_key: str | None = None
    bank_code: str | None = None
    bank_name: str | None = None
    agency: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    holder_name: str | None = None
    holder_document: str | None = None
    is_default: bool = False
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

