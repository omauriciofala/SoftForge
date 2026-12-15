import uuid
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class FinancasAccount(Base):
    """Contas e Carteiras Financeiras (Caixa Físico, Conta Corrente e Cartão de Crédito)."""

    __tablename__ = "financas_accounts"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(
        String(30),
        default="checking",
        index=True,
        nullable=False,
    )  # cash | checking | credit_card | savings | investment | digital_wallet
    bank_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    agency: Mapped[str | None] = mapped_column(String(30), nullable=True)
    account_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pix_key: Mapped[str | None] = mapped_column(String(140), nullable=True)
    credit_limit: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    closing_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    due_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    initial_balance: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    initial_balance_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    color: Mapped[str] = mapped_column(String(20), default="#06064D", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancasCategory(Base):
    """Plano de Contas Hierárquico — Categorias Financeiras (Receitas 1.x e Despesas 2.x)."""

    __tablename__ = "financas_categories"
    __table_args__ = (
        Index("ix_financas_categories_ws_parent", "workspace_id", "parent_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category_type: Mapped[str] = mapped_column(
        String(20),
        default="expense",
        index=True,
        nullable=False,
    )  # income | expense
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancasCostCenter(Base):
    """Centros de Custo e Resultado."""

    __tablename__ = "financas_cost_centers"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancasParty(Base):
    """Favorecidos, Fornecedores e Clientes (PF/PJ) do App Finanças."""

    __tablename__ = "financas_parties"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    trade_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    person_type: Mapped[str] = mapped_column(String(10), default="PJ", nullable=False)  # PF | PJ
    document: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(140), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    uf: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class FinancasPaymentMethod(Base):
    """Formas de Pagamento e Recebimento (PIX, Boleto, TED, Cartão, Espécie)."""

    __tablename__ = "financas_payment_methods"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class FinancasTag(Base):
    """Etiquetas de Classificação Financeira."""

    __tablename__ = "financas_tags"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    color: Mapped[str] = mapped_column(String(20), default="#FC6714", nullable=False)
    status: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)


class FinancasEntry(Base):
    """Títulos Financeiros (Contas a Pagar, Contas a Receber, Transferências e Lançamentos Avulsos)."""

    __tablename__ = "financas_entries"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    entry_type: Mapped[str] = mapped_column(
        String(25),
        default="payable",
        index=True,
        nullable=False,
    )  # payable | receivable | transfer_out | transfer_in
    description: Mapped[str] = mapped_column(String(220), nullable=False)
    document_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    party_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_parties.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    party_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    party_document: Mapped[str | None] = mapped_column(String(30), nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_categories.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    cost_center_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_cost_centers.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_accounts.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    payment_method_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_payment_methods.id", ondelete="SET NULL"),
        nullable=True,
    )
    competence_date: Mapped[str] = mapped_column(String(15), index=True, nullable=False)
    due_date: Mapped[str] = mapped_column(String(15), index=True, nullable=False)
    original_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    interest_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fee_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    paid_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    balance_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        index=True,
        nullable=False,
    )  # pending | partial | paid | cancelled
    last_settlement_date: Mapped[str | None] = mapped_column(String(15), index=True, nullable=True)
    recurrence_type: Mapped[str] = mapped_column(
        String(20),
        default="single",
        nullable=False,
    )  # single | installment | recurring
    recurrence_frequency: Mapped[str | None] = mapped_column(String(20), nullable=True)
    recurrence_group_id: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    installment_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    installment_total: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    tags_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_source: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    external_metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class FinancasSettlement(Base):
    """Baixas Parciais/Totais e Movimentações Efetivadas em Caixa/Bancos."""

    __tablename__ = "financas_settlements"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_entries.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    payment_method_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_payment_methods.id", ondelete="SET NULL"),
        nullable=True,
    )
    settlement_date: Mapped[str] = mapped_column(String(15), index=True, nullable=False)
    principal_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    interest_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fee_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    net_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    document_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)


class FinancasEntryAllocation(Base):
    """Rateio proporcional de um título financeiro entre múltiplas categorias e/ou centros de custo."""

    __tablename__ = "financas_entry_allocations"
    __table_args__ = (
        Index("ix_financas_allocations_ws_entry", "workspace_id", "entry_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_entries.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_categories.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    cost_center_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("financas_cost_centers.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)
