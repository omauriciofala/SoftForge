import calendar
import random
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.text import unaccent_ilike
from src.slices.brasilapi.service import lookup_cnpj
from src.slices.conversa.models import ConversaContact

try:
    from src.slices.pessoas.models import PessoasPerson
except ModuleNotFoundError:  # pragma: no cover - quando pessoas é podada
    PessoasPerson = None  # type: ignore[assignment,misc]

from src.slices.financas.models import (
    FinancasAccount,
    FinancasCategory,
    FinancasCostCenter,
    FinancasEntry,
    FinancasEntryAllocation,
    FinancasParty,
    FinancasPaymentMethod,
    FinancasSettlement,
    FinancasTag,
)
from src.slices.financas.schemas import (
    FinancasAccountCreate,
    FinancasAccountResponse,
    FinancasAccountsOverviewResponse,
    FinancasAccountUpdate,
    FinancasCashFlowResponse,
    FinancasCategoryCreate,
    FinancasCategoryResponse,
    FinancasCategoryUpdate,
    FinancasCostCenterCreate,
    FinancasCostCenterResponse,
    FinancasCostCenterUpdate,
    FinancasDirectMovementRequest,
    FinancasEntriesListResponse,
    FinancasEntryAllocationInput,
    FinancasEntryCreate,
    FinancasEntryDetailResponse,
    FinancasEntryUpdate,
    FinancasOverviewCashFlowPoint,
    FinancasOverviewResponse,
    FinancasOverviewRevenuePoint,
    FinancasOverviewSideSummary,
    FinancasPartyCreate,
    FinancasPartyResponse,
    FinancasPersonEntryCreate,
    FinancasPersonKpis,
    FinancasPersonOverviewResponse,
    FinancasSettlementCreate,
    FinancasSettlementsListResponse,
    FinancasSettlementUpdate,
    FinancasStatementResponse,
    FinancasTagCreate,
    FinancasTagResponse,
    FinancasTransferRequest,
)

VALID_ACCOUNT_TYPES = (
    "cash",
    "checking",
    "credit_card",
    "savings",
    "investment",
    "digital_wallet",
)


def _account_type_label(account_type: str) -> str:
    labels = {
        "cash": "Dinheiro / Caixa Físico",
        "credit_card": "Cartão de Crédito",
        "savings": "Poupança",
        "investment": "Investimento",
        "digital_wallet": "Carteira Digital",
    }
    return labels.get(account_type, "Conta Corrente")


def _advance_date_iso(base_iso: str, steps: int, frequency: str) -> str:
    try:
        dt = date.fromisoformat(base_iso[:10])
    except Exception:
        dt = date.today()
    if steps <= 0:
        return dt.isoformat()
    if frequency == "weekly":
        return (dt + timedelta(weeks=steps)).isoformat()
    if frequency == "biweekly":
        return (dt + timedelta(weeks=steps * 2)).isoformat()
    if frequency == "yearly":
        year = dt.year + steps
        max_day = calendar.monthrange(year, dt.month)[1]
        return date(year, dt.month, min(dt.day, max_day)).isoformat()
    # monthly default
    total_months = (dt.year * 12 + (dt.month - 1)) + steps
    year = total_months // 12
    month = (total_months % 12) + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(dt.day, max_day)).isoformat()


def _parse_iso_day(value: str) -> date | None:
    s = value.strip()[:10]
    if len(s) != 10:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _resolve_period_bounds(
    period: str | None,
    date_from: str | None = None,
    date_to: str | None = None,
    today: date | None = None,
) -> tuple[str, str, str]:
    p = (period or "").strip()
    df = (date_from or "").strip()
    dt = (date_to or "").strip()
    ref = today or date.today()
    if df and dt:
        d_start = _parse_iso_day(df)
        d_end = _parse_iso_day(dt)
        if d_start and d_end:
            start_iso, end_iso = (
                (d_start.isoformat(), d_end.isoformat())
                if d_start <= d_end
                else (d_end.isoformat(), d_start.isoformat())
            )
            return (p or f"{start_iso}..{end_iso}", start_iso, end_iso)
    if p == "all":
        return ("all", "2000-01-01", "2099-12-31")
    if p == "today":
        iso = ref.isoformat()
        return (iso, iso, iso)
    if p == "this_week":
        monday = ref - timedelta(days=ref.weekday())
        sunday = monday + timedelta(days=6)
        return (f"week:{monday.isoformat()}", monday.isoformat(), sunday.isoformat())
    if p.startswith("week:"):
        week_day = _parse_iso_day(p[5:])
        if week_day:
            monday = week_day - timedelta(days=week_day.weekday())
            sunday = monday + timedelta(days=6)
            return (f"week:{monday.isoformat()}", monday.isoformat(), sunday.isoformat())
    if p == "last_30_days":
        start = (ref - timedelta(days=29)).isoformat()
        return ("last_30_days", start, ref.isoformat())
    if p == "last_12_months":
        target_year = ref.year - 1
        max_day = calendar.monthrange(target_year, ref.month)[1]
        start = date(target_year, ref.month, min(ref.day, max_day)).isoformat()
        return ("last_12_months", start, ref.isoformat())
    if ".." in p:
        left, right = p.split("..", 1)
        d_start = _parse_iso_day(left)
        d_end = _parse_iso_day(right)
        if d_start and d_end:
            start_iso, end_iso = (
                (d_start.isoformat(), d_end.isoformat())
                if d_start <= d_end
                else (d_end.isoformat(), d_start.isoformat())
            )
            return (f"{start_iso}..{end_iso}", start_iso, end_iso)
    if len(p) == 10:
        single_day = _parse_iso_day(p)
        if single_day:
            iso = single_day.isoformat()
            return (iso, iso, iso)
    if p == "this_month":
        y, m = ref.year, ref.month
        last_day = calendar.monthrange(y, m)[1]
        return (f"{y:04d}-{m:02d}", f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}")
    if p == "last_month":
        m = ref.month - 1
        y = ref.year
        if m == 0:
            m = 12
            y -= 1
        last_day = calendar.monthrange(y, m)[1]
        return (f"{y:04d}-{m:02d}", f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}")
    if p == "next_month":
        m = ref.month + 1
        y = ref.year
        if m == 13:
            m = 1
            y += 1
        last_day = calendar.monthrange(y, m)[1]
        return (f"{y:04d}-{m:02d}", f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}")
    if p == "this_year":
        return (f"{ref.year:04d}", f"{ref.year:04d}-01-01", f"{ref.year:04d}-12-31")
    if p == "last_year":
        y = ref.year - 1
        return (f"{y:04d}", f"{y:04d}-01-01", f"{y:04d}-12-31")
    if len(p) == 4 and p.isdigit():
        return (p, f"{p}-01-01", f"{p}-12-31")
    if len(p) == 7 and p[4] == "-" and p[:4].isdigit() and p[5:7].isdigit():
        y = int(p[:4])
        m = int(p[5:7])
        m = max(1, min(12, m))
        last_day = calendar.monthrange(y, m)[1]
        return (f"{y:04d}-{m:02d}", f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}")
    y, m = ref.year, ref.month
    last_day = calendar.monthrange(y, m)[1]
    return (f"{y:04d}-{m:02d}", f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}")


async def ensure_financas_defaults(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Provisiona automaticamente Contas, Plano de Contas, Centros de Custo, Formas de Pagamento e Tags para o Workspace."""
    existing_acc = await db.scalar(
        select(func.count(FinancasAccount.id)).where(FinancasAccount.workspace_id == workspace_id)
    )
    first_of_month = date.today().replace(day=1).isoformat()
    if not existing_acc:
        db.add_all(
            [
                FinancasAccount(
                    workspace_id=workspace_id,
                    name="Caixa Físico (Dinheiro)",
                    account_type="cash",
                    bank_name="Caixa Interno",
                    initial_balance=0.0,
                    initial_balance_date=first_of_month,
                    color="#16a34a",
                    is_default=False,
                    status=True,
                    observations="Carteira física para movimentações em espécie.",
                ),
                FinancasAccount(
                    workspace_id=workspace_id,
                    name="Conta Corrente Principal",
                    account_type="checking",
                    bank_code="001",
                    bank_name="Banco Principal",
                    agency="0001",
                    account_number="12345-6",
                    initial_balance=0.0,
                    initial_balance_date=first_of_month,
                    color="#06064D",
                    is_default=True,
                    status=True,
                    observations="Conta bancária principal para pagamentos e recebimentos.",
                ),
                FinancasAccount(
                    workspace_id=workspace_id,
                    name="Cartão de Crédito Corporativo",
                    account_type="credit_card",
                    bank_name="Cartão Empresarial",
                    account_number="**** 0000",
                    credit_limit=15000.0,
                    closing_day=25,
                    due_day=5,
                    initial_balance=0.0,
                    initial_balance_date=first_of_month,
                    color="#7c3aed",
                    is_default=False,
                    status=True,
                    observations="Cartão corporativo para despesas operacionais e assinaturas.",
                ),
            ]
        )

    existing_pm = await db.scalar(
        select(func.count(FinancasPaymentMethod.id)).where(
            FinancasPaymentMethod.workspace_id == workspace_id
        )
    )
    if not existing_pm:
        for pm_name in [
            "PIX",
            "Boleto Bancário",
            "Transferência / TED",
            "Dinheiro (Espécie)",
            "Cartão de Crédito",
            "Cartão de Débito",
            "Débito Automático",
        ]:
            db.add(FinancasPaymentMethod(workspace_id=workspace_id, name=pm_name, status=True))

    existing_tags = await db.scalar(
        select(func.count(FinancasTag.id)).where(FinancasTag.workspace_id == workspace_id)
    )
    if not existing_tags:
        for tag_name, tag_color in [
            ("Urgente / Prioritário", "#dc2626"),
            ("Recorrente / Mensal", "#2563eb"),
            ("Impostos & Tributos", "#d97706"),
            ("Infraestrutura & Operação", "#7c3aed"),
            ("Frota & Campo", "#16a34a"),
            ("Reembolsável", "#0891b2"),
        ]:
            db.add(
                FinancasTag(
                    workspace_id=workspace_id,
                    name=tag_name,
                    color=tag_color,
                    status=True,
                )
            )

    existing_cc = await db.scalar(
        select(func.count(FinancasCostCenter.id)).where(
            FinancasCostCenter.workspace_id == workspace_id
        )
    )
    if not existing_cc:
        for cc_code, cc_name, cc_desc in [
            ("CC-01", "Administrativo & Geral", "Despesas administrativas, contabilidade e backoffice."),
            ("CC-02", "Operações & Campo", "Equipes técnicas, insumos, atendimento e projetos."),
            ("CC-03", "Comercial & Marketing", "Vendas, tráfego pago, comissões e eventos."),
            ("CC-04", "Tecnologia & Infraestrutura", "Servidores, licenças SaaS, links e telecom."),
            ("CC-05", "Frota & Logística", "Combustível, manutenção veicular, pedágios e fretes."),
            ("CC-06", "Diretoria & Societário", "Pró-labore, jurídico estratégico e governança."),
        ]:
            db.add(
                FinancasCostCenter(
                    workspace_id=workspace_id,
                    code=cc_code,
                    name=cc_name,
                    description=cc_desc,
                    status=True,
                )
            )

    existing_cat = await db.scalar(
        select(func.count(FinancasCategory.id)).where(
            FinancasCategory.workspace_id == workspace_id
        )
    )
    if not existing_cat:
        code_to_id: dict[str, uuid.UUID] = {}
        for code, name, cat_type, parent_code, desc in DEFAULT_HIERARCHICAL_CATEGORIES:
            cat_id = uuid.uuid4()
            code_to_id[code] = cat_id
            db.add(
                FinancasCategory(
                    id=cat_id,
                    workspace_id=workspace_id,
                    code=code,
                    name=name,
                    category_type=cat_type,
                    parent_id=code_to_id.get(parent_code) if parent_code else None,
                    description=desc,
                    status=True,
                )
            )

    await db.commit()


# =============================================================================
# 1. CONTAS & CARTEIRAS FINANCEIRAS (/app/financas/contas)
# =============================================================================


async def list_accounts_overview(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    account_type: str | None = None,
    q: str | None = None,
) -> FinancasAccountsOverviewResponse:
    await ensure_financas_defaults(db, workspace_id)

    stmt = select(FinancasAccount).where(FinancasAccount.workspace_id == workspace_id)
    if account_type and account_type in ("cash", "checking", "credit_card"):
        stmt = stmt.where(FinancasAccount.account_type == account_type)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                FinancasAccount.name.ilike(like),
                FinancasAccount.bank_name.ilike(like),
                FinancasAccount.account_number.ilike(like),
                FinancasAccount.pix_key.ilike(like),
            )
        )
    stmt = stmt.order_by(FinancasAccount.is_default.desc(), FinancasAccount.name.asc())
    accounts = list((await db.scalars(stmt)).all())

    # Carrega todas as baixas e títulos em aberto do workspace para cálculo sem N+1
    settlements_stmt = (
        select(
            FinancasSettlement.account_id,
            FinancasEntry.entry_type,
            func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
            func.count(FinancasSettlement.id),
        )
        .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
        .where(
            FinancasSettlement.workspace_id == workspace_id,
            FinancasEntry.status != "cancelled",
        )
        .group_by(FinancasSettlement.account_id, FinancasEntry.entry_type)
    )
    settlements_rows = (await db.execute(settlements_stmt)).all()

    inflows_by_acc: dict[uuid.UUID, float] = {}
    outflows_by_acc: dict[uuid.UUID, float] = {}
    count_by_acc: dict[uuid.UUID, int] = {}

    for acc_id, entry_type, sum_net, cnt in settlements_rows:
        count_by_acc[acc_id] = count_by_acc.get(acc_id, 0) + int(cnt or 0)
        if entry_type in ("receivable", "transfer_in"):
            inflows_by_acc[acc_id] = inflows_by_acc.get(acc_id, 0.0) + float(sum_net or 0.0)
        else:
            outflows_by_acc[acc_id] = outflows_by_acc.get(acc_id, 0.0) + float(sum_net or 0.0)

    pending_stmt = (
        select(
            FinancasEntry.account_id,
            FinancasEntry.entry_type,
            func.coalesce(func.sum(FinancasEntry.balance_amount), 0.0),
        )
        .where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.status.in_(["pending", "partial"]),
            FinancasEntry.account_id.is_not(None),
        )
        .group_by(FinancasEntry.account_id, FinancasEntry.entry_type)
    )
    pending_rows = (await db.execute(pending_stmt)).all()
    pending_in_by_acc: dict[uuid.UUID, float] = {}
    pending_out_by_acc: dict[uuid.UUID, float] = {}

    for pending_acc_id, entry_type, sum_bal in pending_rows:
        if not pending_acc_id:
            continue
        if entry_type == "receivable":
            pending_in_by_acc[pending_acc_id] = pending_in_by_acc.get(pending_acc_id, 0.0) + float(
                sum_bal or 0.0
            )
        elif entry_type == "payable":
            pending_out_by_acc[pending_acc_id] = pending_out_by_acc.get(pending_acc_id, 0.0) + float(
                sum_bal or 0.0
            )

    rows: list[FinancasAccountResponse] = []
    total_cash = 0.0
    total_checking = 0.0
    total_cc_open = 0.0
    total_cc_limit = 0.0
    count_cash = 0
    count_checking = 0
    count_cc = 0

    for acc in accounts:
        initial = float(acc.initial_balance or 0.0)
        inflows = round(inflows_by_acc.get(acc.id, 0.0), 2)
        outflows = round(outflows_by_acc.get(acc.id, 0.0), 2)
        pending_in = round(pending_in_by_acc.get(acc.id, 0.0), 2)
        pending_out = round(pending_out_by_acc.get(acc.id, 0.0), 2)
        credit_limit = round(float(acc.credit_limit or 0.0), 2)
        current_balance = round(initial + inflows - outflows, 2)
        projected_balance = round(current_balance + pending_in - pending_out, 2)
        available_limit = (
            max(0.0, round(credit_limit - pending_out, 2))
            if acc.account_type == "credit_card"
            else 0.0
        )

        if acc.account_type == "cash":
            count_cash += 1
            if acc.status:
                total_cash += current_balance
        elif acc.account_type in ("checking", "savings", "investment", "digital_wallet"):
            count_checking += 1
            if acc.status:
                total_checking += current_balance
        elif acc.account_type == "credit_card":
            count_cc += 1
            if acc.status:
                total_cc_open += pending_out
                total_cc_limit += credit_limit

        rows.append(
            FinancasAccountResponse(
                id=acc.id,
                workspace_id=acc.workspace_id,
                name=acc.name,
                account_type=acc.account_type,
                account_type_label=_account_type_label(acc.account_type),
                bank_code=acc.bank_code,
                bank_name=acc.bank_name,
                agency=acc.agency,
                account_number=acc.account_number,
                pix_key=acc.pix_key,
                credit_limit=credit_limit,
                closing_day=acc.closing_day,
                due_day=acc.due_day,
                initial_balance=initial,
                initial_balance_date=acc.initial_balance_date,
                total_inflows=inflows,
                total_outflows=outflows,
                pending_inflows=pending_in,
                pending_outflows=pending_out,
                current_balance=current_balance,
                projected_balance=projected_balance,
                available_limit=available_limit,
                settlements_count=count_by_acc.get(acc.id, 0),
                color=acc.color or "#06064D",
                is_default=acc.is_default,
                status=acc.status,
                observations=acc.observations,
            )
        )

    return FinancasAccountsOverviewResponse(
        rows=rows,
        metrics={
            "total_count": len(rows),
            "cash_count": count_cash,
            "checking_count": count_checking,
            "credit_card_count": count_cc,
            "cash_balance": round(total_cash, 2),
            "checking_balance": round(total_checking, 2),
            "immediate_liquidity": round(total_cash + total_checking, 2),
            "credit_card_open_invoice": round(total_cc_open, 2),
            "credit_card_limit": round(total_cc_limit, 2),
        },
    )


async def create_account(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasAccountCreate,
) -> FinancasAccountResponse:
    if payload.is_default:
        existing_defaults = (
            await db.scalars(
                select(FinancasAccount).where(
                    FinancasAccount.workspace_id == workspace_id,
                    FinancasAccount.is_default.is_(True),
                )
            )
        ).all()
        for item in existing_defaults:
            item.is_default = False

    acc_type = payload.account_type if payload.account_type in VALID_ACCOUNT_TYPES else "checking"
    acc = FinancasAccount(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        account_type=acc_type,
        bank_code=(payload.bank_code or "").strip() or None,
        bank_name=(payload.bank_name or "").strip() or None,
        agency=(payload.agency or "").strip() or None,
        account_number=(payload.account_number or "").strip() or None,
        pix_key=(payload.pix_key or "").strip() or None,
        credit_limit=round(float(payload.credit_limit or 0.0), 2),
        closing_day=payload.closing_day,
        due_day=payload.due_day,
        initial_balance=round(float(payload.initial_balance or 0.0), 2),
        initial_balance_date=payload.initial_balance_date or date.today().replace(day=1).isoformat(),
        color=payload.color or "#06064D",
        is_default=payload.is_default,
        status=payload.status,
        observations=(payload.observations or "").strip() or None,
    )
    db.add(acc)
    await db.commit()
    await db.refresh(acc)
    overview = await list_accounts_overview(db, workspace_id)
    for row in overview.rows:
        if row.id == acc.id:
            return row
    raise HTTPException(status_code=404, detail="Conta criada não localizada.")


async def update_account(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: FinancasAccountUpdate,
) -> FinancasAccountResponse:
    acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    if not acc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conta não encontrada.")

    if payload.is_default is True:
        others = (
            await db.scalars(
                select(FinancasAccount).where(
                    FinancasAccount.workspace_id == workspace_id,
                    FinancasAccount.id != account_id,
                )
            )
        ).all()
        for o in others:
            o.is_default = False

    for field, val in payload.model_dump(exclude_unset=True).items():
        if field == "account_type" and val not in VALID_ACCOUNT_TYPES:
            continue
        setattr(acc, field, val)

    await db.commit()
    overview = await list_accounts_overview(db, workspace_id)
    for row in overview.rows:
        if row.id == account_id:
            return row
    raise HTTPException(status_code=404, detail="Conta não encontrada.")


async def delete_account(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
) -> dict[str, Any]:
    acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")

    has_settlements = await db.scalar(
        select(func.count(FinancasSettlement.id)).where(
            FinancasSettlement.account_id == account_id,
            FinancasSettlement.workspace_id == workspace_id,
        )
    )
    has_entries = await db.scalar(
        select(func.count(FinancasEntry.id)).where(
            FinancasEntry.account_id == account_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if (has_settlements or 0) > 0 or (has_entries or 0) > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Não é possível excluir esta conta pois existem lançamentos ou movimentações vinculados. Inative-a se necessário.",
        )

    await db.delete(acc)
    await db.commit()
    return {"deleted": True, "message": "Conta / Carteira excluída com sucesso."}


async def transfer_between_accounts(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasTransferRequest,
) -> dict[str, Any]:
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selecione contas de origem e destino diferentes.",
        )
    from_acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == payload.from_account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    to_acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == payload.to_account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    if not from_acc or not to_acc:
        raise HTTPException(status_code=404, detail="Conta de origem ou destino inválida.")

    amount = round(float(payload.amount), 2)
    t_date = (payload.transfer_date or date.today().isoformat())[:10]
    group_code = f"TRF-{datetime.now().strftime('%y%m%d%H%M')}-{random.randint(10, 99)}"
    base_desc = (payload.description or "").strip()
    desc_out = f"{base_desc} (Para: {to_acc.name})" if base_desc else f"Transferência enviada para {to_acc.name}"
    desc_in = f"{base_desc} (De: {from_acc.name})" if base_desc else f"Transferência recebida de {from_acc.name}"

    out_entry = FinancasEntry(
        workspace_id=workspace_id,
        code=f"{group_code}-S",
        entry_type="transfer_out",
        description=desc_out[:220],
        document_number=group_code,
        party_name=f"Para: {to_acc.name}",
        account_id=from_acc.id,
        competence_date=t_date,
        due_date=t_date,
        original_amount=amount,
        paid_amount=amount,
        balance_amount=0.0,
        status="paid",
        last_settlement_date=t_date,
        recurrence_type="single",
        recurrence_group_id=group_code,
    )
    in_entry = FinancasEntry(
        workspace_id=workspace_id,
        code=f"{group_code}-E",
        entry_type="transfer_in",
        description=desc_in[:220],
        document_number=group_code,
        party_name=f"De: {from_acc.name}",
        account_id=to_acc.id,
        competence_date=t_date,
        due_date=t_date,
        original_amount=amount,
        paid_amount=amount,
        balance_amount=0.0,
        status="paid",
        last_settlement_date=t_date,
        recurrence_type="single",
        recurrence_group_id=group_code,
    )
    db.add_all([out_entry, in_entry])
    await db.flush()

    db.add_all(
        [
            FinancasSettlement(
                workspace_id=workspace_id,
                entry_id=out_entry.id,
                account_id=from_acc.id,
                settlement_date=t_date,
                principal_amount=amount,
                net_amount=amount,
                document_ref=group_code,
                observations=desc_out,
            ),
            FinancasSettlement(
                workspace_id=workspace_id,
                entry_id=in_entry.id,
                account_id=to_acc.id,
                settlement_date=t_date,
                principal_amount=amount,
                net_amount=amount,
                document_ref=group_code,
                observations=desc_in,
            ),
        ]
    )
    await db.commit()
    return {
        "status": "ok",
        "group_code": group_code,
        "message": f"Transferência de R$ {amount:,.2f} entre {from_acc.name} e {to_acc.name} registrada com sucesso.",
    }


# =============================================================================
# 2. CATEGORIAS FINANCEIRAS (/app/financas/categorias)
# =============================================================================


DEFAULT_HIERARCHICAL_CATEGORIES: tuple[tuple[str, str, str, str | None, str], ...] = (
    # Receitas (1.x)
    ("1.1", "RECEITAS OPERACIONAIS", "income", None, "Entradas operacionais principais do negócio."),
    ("1.1.01", "SERVIÇOS E RECORRÊNCIA", "income", "1.1", "Faturamento recorrente, contratos e serviços."),
    ("1.1.01.01", "Mensalidades e Contratos", "income", "1.1.01", "Faturamento recorrente e assinaturas ativas."),
    ("1.1.01.02", "Projetos, Implantações e Consultoria", "income", "1.1.01", "Receitas de escopo fechado e ativações."),
    ("1.1.02", "VENDAS DE PRODUTOS", "income", "1.1", "Comercialização de materiais, hardware e mercadorias."),
    ("1.1.02.01", "Venda de Produtos e Equipamentos", "income", "1.1.02", "Venda direta de equipamentos e insumos."),
    ("1.2", "RECEITAS FINANCEIRAS E OUTRAS", "income", None, "Juros, rendimentos e entradas não operacionais."),
    ("1.2.01", "RECEITAS FINANCEIRAS", "income", "1.2", "Ganhos sobre aplicações, juros e descontos."),
    ("1.2.01.01", "Rendimentos de Aplicações", "income", "1.2.01", "Rentabilidade de contas remuneradas e CDBs."),
    ("1.2.01.02", "Juros e Multas Recebidos", "income", "1.2.01", "Encargos recebidos por atraso de clientes."),
    ("1.2.01.03", "Descontos Obtidos", "income", "1.2.01", "Descontos financeiros concedidos por fornecedores."),
    ("1.2.02", "OUTRAS ENTRADAS", "income", "1.2", "Reembolsos, recuperações e créditos diversos."),
    ("1.2.02.01", "Reembolsos e Recuperações", "income", "1.2.02", "Estornos, devoluções e ressarcimentos."),
    # Despesas (2.x)
    ("2.1", "CUSTOS DIRETOS / VARIÁVEIS", "expense", None, "Custos ligados diretamente à entrega e faturamento."),
    ("2.1.01", "FORNECEDORES E OPERAÇÃO", "expense", "2.1", "Prestadores, materiais e parceiros operacionais."),
    ("2.1.01.01", "Insumos e Materiais", "expense", "2.1.01", "Compras de materiais de operação e estoque."),
    ("2.1.01.02", "Serviços Terceirizados / PJ", "expense", "2.1.01", "Prestadores PJ e mão de obra terceirizada."),
    ("2.1.02", "IMPOSTOS SOBRE FATURAMENTO", "expense", "2.1", "Tributos incidentes sobre receita e serviços."),
    ("2.1.02.01", "Impostos, Taxas e Tributos (DAS / ISS / IRPJ)", "expense", "2.1.02", "Tributos federais, estaduais e municipais."),
    ("2.2", "DESPESAS COM PESSOAL E SÓCIOS", "expense", None, "Folha de pagamento, pró-labore, benefícios e encargos."),
    ("2.2.01", "SALÁRIOS E PRÓ-LABORE", "expense", "2.2", "Remuneração mensal de colaboradores e sócios."),
    ("2.2.01.01", "Salários Mensais", "expense", "2.2.01", "Folha salarial regular de colaboradores."),
    ("2.2.01.02", "Adiantamento Salarial (Vale)", "expense", "2.2.01", "Adiantamentos quinzenais de salário."),
    ("2.2.01.03", "13º Salário", "expense", "2.2.01", "Parcelas e provisões de décimo terceiro salário."),
    ("2.2.01.04", "Férias e 1/3 Constitucional", "expense", "2.2.01", "Pagamento de férias e adicional constitucional."),
    ("2.2.01.05", "Pró-Labore", "expense", "2.2.01", "Retiradas mensais dos sócios administradores."),
    ("2.2.02", "BENEFÍCIOS E ENCARGOS", "expense", "2.2", "Benefícios trabalhistas e guias previdenciárias."),
    ("2.2.02.01", "Vale Refeição / Alimentação (VR / VA)", "expense", "2.2.02", "Recargas de vale-refeição e alimentação."),
    ("2.2.02.02", "Vale Transporte (VT)", "expense", "2.2.02", "Recargas de vale-transporte e auxílio deslocamento."),
    ("2.2.02.03", "FGTS, INSS e Encargos Trabalhistas", "expense", "2.2.02", "Guias mensais de FGTS, INSS e encargos sociais."),
    ("2.3", "DESPESAS ADMINISTRATIVAS E INFRAESTRUTURA", "expense", None, "Despesas fixas de operação, TI, estrutura e frota."),
    ("2.3.01", "OCUPAÇÃO E UTILIDADES", "expense", "2.3", "Despesas de imóveis, energia e conectividade."),
    ("2.3.01.01", "Aluguel e Condomínio", "expense", "2.3.01", "Locação de sede, IPTU e taxa condominial."),
    ("2.3.01.02", "Energia Elétrica, Água e Telecom", "expense", "2.3.01", "Contas de consumo e links de internet/telefonia."),
    ("2.3.02", "TECNOLOGIA E SOFTWARES", "expense", "2.3", "Sistemas, nuvem e assinaturas digitais."),
    ("2.3.02.01", "Cloud, Hospedagem e APIs", "expense", "2.3.02", "Servidores cloud, WhatsApp API, IA e domínios."),
    ("2.3.02.02", "Licenças de Software e ERPs", "expense", "2.3.02", "Assinaturas de softwares corporativos e ferramentas."),
    ("2.3.03", "FROTA E DESLOCAMENTOS", "expense", "2.3", "Mobilidade urbana, manutenção veicular e viagens."),
    ("2.3.03.01", "Combustível e Manutenção de Frota", "expense", "2.3.03", "Abastecimentos, revisões e seguros veiculares."),
    ("2.3.03.02", "Viagens e Hospedagens", "expense", "2.3.03", "Passagens, diárias e deslocamentos a serviço."),
    ("2.4", "DESPESAS COMERCIAIS E MARKETING", "expense", None, "Investimentos em aquisição de clientes e vendas."),
    ("2.4.01", "MARKETING E VENDAS", "expense", "2.4", "Mídia paga, comissões comerciais e eventos."),
    ("2.4.01.01", "Tráfego Pago e Anúncios", "expense", "2.4.01", "Campanhas em Meta Ads, Google Ads e divulgação."),
    ("2.4.01.02", "Comissões e Eventos", "expense", "2.4.01", "Comissionamento de vendas, brindes e feiras."),
    ("2.5", "DESPESAS FINANCEIRAS", "expense", None, "Custos bancários e encargos financeiros."),
    ("2.5.01", "BANCOS E ENCARGOS", "expense", "2.5", "Tarifas de conta, boletos, juros e IOF."),
    ("2.5.01.01", "Tarifas Bancárias, Boletos e PIX", "expense", "2.5.01", "Tarifas de manutenção de conta e compensação."),
    ("2.5.01.02", "Juros, Multas e IOF", "expense", "2.5.01", "Encargos por atraso e impostos sobre operações."),
)


def _category_code_sort_key(code: str, name: str) -> tuple[Any, ...]:
    """Chave de ordenação natural por segmentos numéricos do código (ex.: 2.2 antes de 2.10)."""
    parts: list[tuple[int, int, str]] = []
    for tok in re.findall(r"\d+|[a-zA-Z]+", (code or "").strip()):
        if tok.isdigit():
            parts.append((0, int(tok), ""))
        else:
            parts.append((1, 0, tok.lower()))
    return (tuple(parts), (name or "").strip().lower())


def _build_category_tree_context(
    all_cats: list[FinancasCategory],
) -> tuple[
    dict[uuid.UUID, FinancasCategory],
    dict[uuid.UUID, list[FinancasCategory]],
    dict[uuid.UUID, int],
    dict[uuid.UUID, str],
]:
    by_id = {c.id: c for c in all_cats}
    children_map: dict[uuid.UUID, list[FinancasCategory]] = {c.id: [] for c in all_cats}
    for c in all_cats:
        if c.parent_id and c.parent_id in by_id and c.parent_id != c.id:
            children_map[c.parent_id].append(c)

    for cid in children_map:
        children_map[cid].sort(key=lambda item: _category_code_sort_key(item.code, item.name))

    level_map: dict[uuid.UUID, int] = {}
    full_path_map: dict[uuid.UUID, str] = {}
    for c in all_cats:
        chain_names: list[str] = []
        curr: FinancasCategory | None = c
        visited: set[uuid.UUID] = set()
        while curr is not None and curr.id not in visited:
            visited.add(curr.id)
            chain_names.append(curr.name)
            curr = by_id.get(curr.parent_id) if curr.parent_id else None
        level_map[c.id] = len(chain_names)
        full_path_map[c.id] = " › ".join(reversed(chain_names))

    return by_id, children_map, level_map, full_path_map


def _get_subtree_height(
    category_id: uuid.UUID,
    children_map: dict[uuid.UUID, list[FinancasCategory]],
    visited: set[uuid.UUID] | None = None,
) -> int:
    seen = visited if visited is not None else set()
    if category_id in seen:
        return 1
    seen.add(category_id)
    children = children_map.get(category_id, [])
    if not children:
        return 1
    return 1 + max(_get_subtree_height(ch.id, children_map, seen) for ch in children)


async def _get_category_descendant_ids(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
) -> list[uuid.UUID]:
    """Retorna `[category_id, ...descendentes]` para expansão automática de filtros por Grupo/Subgrupo."""
    rows = (
        await db.execute(
            select(FinancasCategory.id, FinancasCategory.parent_id).where(
                FinancasCategory.workspace_id == workspace_id
            )
        )
    ).all()
    children_map: dict[uuid.UUID, list[uuid.UUID]] = {}
    for cid, pid in rows:
        if pid is not None and pid != cid:
            children_map.setdefault(pid, []).append(cid)

    result: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    queue: list[uuid.UUID] = [category_id]
    while queue:
        curr = queue.pop(0)
        if curr in seen:
            continue
        seen.add(curr)
        result.append(curr)
        queue.extend(children_map.get(curr, []))
    return result


async def _assert_leaf_category(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID | None,
) -> None:
    """Garante que lançamentos financeiros sejam vinculados apenas a categorias folha (sem subcategorias)."""
    if category_id is None:
        return
    cat = await db.scalar(
        select(FinancasCategory).where(
            FinancasCategory.id == category_id,
            FinancasCategory.workspace_id == workspace_id,
        )
    )
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria financeira não encontrada.")

    children_count = await db.scalar(
        select(func.count(FinancasCategory.id)).where(
            FinancasCategory.workspace_id == workspace_id,
            FinancasCategory.parent_id == category_id,
        )
    )
    if int(children_count or 0) > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'A categoria "{cat.code} - {cat.name}" é sintética (grupo/subgrupo). Selecione uma categoria folha para registrar lançamentos.',
        )


async def _validate_category_hierarchy(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    code: str,
    category_type: str,
    parent_id: uuid.UUID | None,
    exclude_category_id: uuid.UUID | None = None,
) -> None:
    """Valida código único, natureza consistente, anti-ciclo, limite de 3 níveis e proteção do pai com lançamentos."""
    clean_code = code.strip()
    if not clean_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O código da categoria financeira é obrigatório.",
        )

    dup_stmt = select(FinancasCategory.id).where(
        FinancasCategory.workspace_id == workspace_id,
        func.lower(FinancasCategory.code) == clean_code.lower(),
    )
    if exclude_category_id is not None:
        dup_stmt = dup_stmt.where(FinancasCategory.id != exclude_category_id)
    if await db.scalar(dup_stmt) is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Já existe uma categoria financeira com o código "{clean_code}".',
        )

    all_cats = list(
        (
            await db.scalars(
                select(FinancasCategory).where(FinancasCategory.workspace_id == workspace_id)
            )
        ).all()
    )
    by_id, children_map, level_map, _ = _build_category_tree_context(all_cats)

    if exclude_category_id is not None and exclude_category_id in by_id:
        existing = by_id[exclude_category_id]
        if category_type != existing.category_type and children_map.get(exclude_category_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Não é possível alterar a natureza (receita/despesa) de uma categoria que possui subcategorias.",
            )

    if parent_id is None:
        return

    parent = by_id.get(parent_id)
    if not parent:
        raise HTTPException(status_code=404, detail="Categoria pai não encontrada.")

    if parent.category_type != category_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A subcategoria deve possuir a mesma natureza (receita/despesa) da categoria pai.",
        )

    if exclude_category_id is not None:
        if parent_id == exclude_category_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uma categoria não pode ser vinculada como subcategoria dela mesma.",
            )
        curr: FinancasCategory | None = parent
        visited: set[uuid.UUID] = set()
        while curr is not None and curr.id not in visited:
            if curr.id == exclude_category_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Movimentação inválida: não é permitido criar ciclo na hierarquia de categorias.",
                )
            visited.add(curr.id)
            curr = by_id.get(curr.parent_id) if curr.parent_id else None

    parent_level = level_map.get(parent_id, 1)
    moving_height = _get_subtree_height(exclude_category_id, children_map) if exclude_category_id else 1
    if parent_level + moving_height > 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A hierarquia de categorias suporta no máximo 3 níveis (Grupo › Subgrupo › Categoria).",
        )

    parent_entries = await db.scalar(
        select(func.count(FinancasEntry.id)).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.category_id == parent_id,
            FinancasEntry.status != "cancelled",
        )
    )
    parent_allocs = await db.scalar(
        select(func.count(FinancasEntryAllocation.id))
        .join(FinancasEntry, FinancasEntry.id == FinancasEntryAllocation.entry_id)
        .where(
            FinancasEntryAllocation.workspace_id == workspace_id,
            FinancasEntryAllocation.category_id == parent_id,
            FinancasEntry.status != "cancelled",
        )
    )
    total_parent_links = int(parent_entries or 0) + int(parent_allocs or 0)
    if total_parent_links > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Não é possível criar subcategorias sob "{parent.code} - {parent.name}" pois ela já possui {total_parent_links} lançamento(s) vinculado(s).',
        )


async def _build_enriched_categories(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_type: str | None = None,
    q: str | None = None,
) -> list[FinancasCategoryResponse]:
    all_cats = list(
        (
            await db.scalars(
                select(FinancasCategory).where(FinancasCategory.workspace_id == workspace_id)
            )
        ).all()
    )
    by_id, children_map, level_map, full_path_map = _build_category_tree_context(all_cats)

    has_alloc_subq = exists(
        select(FinancasEntryAllocation.id).where(
            FinancasEntryAllocation.entry_id == FinancasEntry.id
        )
    )
    usage_stmt = (
        select(
            FinancasEntry.category_id,
            func.count(FinancasEntry.id),
            func.coalesce(func.sum(FinancasEntry.original_amount), 0.0),
        )
        .where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.status != "cancelled",
            FinancasEntry.category_id.is_not(None),
            ~has_alloc_subq,
        )
        .group_by(FinancasEntry.category_id)
    )
    usage_rows = (await db.execute(usage_stmt)).all()
    cnt_map = {cid: int(cnt or 0) for cid, cnt, _ in usage_rows if cid}
    amt_map = {cid: round(float(amt or 0.0), 2) for cid, _, amt in usage_rows if cid}

    alloc_usage_stmt = (
        select(
            FinancasEntryAllocation.category_id,
            func.count(func.distinct(FinancasEntryAllocation.entry_id)),
            func.coalesce(func.sum(FinancasEntryAllocation.amount), 0.0),
        )
        .join(FinancasEntry, FinancasEntry.id == FinancasEntryAllocation.entry_id)
        .where(
            FinancasEntryAllocation.workspace_id == workspace_id,
            FinancasEntry.status != "cancelled",
            FinancasEntryAllocation.category_id.is_not(None),
        )
        .group_by(FinancasEntryAllocation.category_id)
    )
    for cid, cnt, amt in (await db.execute(alloc_usage_stmt)).all():
        if not cid:
            continue
        cnt_map[cid] = cnt_map.get(cid, 0) + int(cnt or 0)
        amt_map[cid] = round(amt_map.get(cid, 0.0) + float(amt or 0.0), 2)

    # Consolidação bottom-up dos filhos para os pais (nível 3 -> 2 -> 1)
    cons_cnt: dict[uuid.UUID, int] = {}
    cons_amt: dict[uuid.UUID, float] = {}
    for cat in sorted(all_cats, key=lambda item: level_map.get(item.id, 1), reverse=True):
        children = children_map.get(cat.id, [])
        c_cnt = cnt_map.get(cat.id, 0) + sum(cons_cnt.get(ch.id, 0) for ch in children)
        c_amt = amt_map.get(cat.id, 0.0) + sum(cons_amt.get(ch.id, 0.0) for ch in children)
        cons_cnt[cat.id] = c_cnt
        cons_amt[cat.id] = round(c_amt, 2)

    eligible = [
        c
        for c in all_cats
        if category_type not in ("income", "expense") or c.category_type == category_type
    ]
    eligible_ids = {c.id for c in eligible}

    if q and q.strip():
        ql = q.strip().lower()
        keep_ids: set[uuid.UUID] = set()
        for c in eligible:
            if (
                ql in (c.code or "").lower()
                or ql in (c.name or "").lower()
                or ql in (c.description or "").lower()
            ):
                curr: FinancasCategory | None = c
                visited: set[uuid.UUID] = set()
                while curr is not None and curr.id not in visited:
                    if curr.id in eligible_ids:
                        keep_ids.add(curr.id)
                    visited.add(curr.id)
                    curr = by_id.get(curr.parent_id) if curr.parent_id else None
        visible_ids = keep_ids
    else:
        visible_ids = eligible_ids

    # Ordenação hierárquica em profundidade (pai seguido imediatamente pelos filhos ordenados)
    roots = sorted(
        (
            by_id[cid]
            for cid in visible_ids
            if by_id[cid].parent_id is None or by_id[cid].parent_id not in visible_ids
        ),
        key=lambda item: _category_code_sort_key(item.code, item.name),
    )
    ordered: list[FinancasCategory] = []
    emitted: set[uuid.UUID] = set()

    def _visit(node: FinancasCategory) -> None:
        if node.id in emitted:
            return
        emitted.add(node.id)
        ordered.append(node)
        for ch in children_map.get(node.id, []):
            if ch.id in visible_ids:
                _visit(ch)

    for root in roots:
        _visit(root)

    return [
        FinancasCategoryResponse(
            id=c.id,
            workspace_id=c.workspace_id,
            code=c.code,
            name=c.name,
            category_type=c.category_type,
            parent_id=c.parent_id,
            parent_name=by_id[c.parent_id].name if c.parent_id and c.parent_id in by_id else None,
            status=c.status,
            description=c.description,
            entries_count=cnt_map.get(c.id, 0),
            subcategories_count=len(children_map.get(c.id, [])),
            total_amount=amt_map.get(c.id, 0.0),
            level=level_map.get(c.id, 1),
            is_leaf=len(children_map.get(c.id, [])) == 0,
            can_receive_entries=len(children_map.get(c.id, [])) == 0 and bool(c.status),
            full_path=full_path_map.get(c.id, c.name),
            consolidated_entries_count=cons_cnt.get(c.id, 0),
            consolidated_total_amount=cons_amt.get(c.id, 0.0),
        )
        for c in ordered
    ]


async def list_categories(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_type: str | None = None,
    q: str | None = None,
) -> list[FinancasCategoryResponse]:
    await ensure_financas_defaults(db, workspace_id)
    return await _build_enriched_categories(db, workspace_id, category_type=category_type, q=q)


async def create_category(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasCategoryCreate,
) -> FinancasCategoryResponse:
    await ensure_financas_defaults(db, workspace_id)
    cat_type = "income" if payload.category_type == "income" else "expense"
    clean_code = payload.code.strip()
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O nome da categoria financeira é obrigatório.",
        )

    await _validate_category_hierarchy(
        db,
        workspace_id,
        code=clean_code,
        category_type=cat_type,
        parent_id=payload.parent_id,
    )

    cat = FinancasCategory(
        workspace_id=workspace_id,
        code=clean_code,
        name=clean_name,
        category_type=cat_type,
        parent_id=payload.parent_id,
        status=payload.status,
        description=(payload.description or "").strip() or None,
    )
    db.add(cat)
    await db.commit()
    enriched = await _build_enriched_categories(db, workspace_id)
    return next(item for item in enriched if item.id == cat.id)


async def update_category(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: FinancasCategoryUpdate,
) -> FinancasCategoryResponse:
    cat = await db.scalar(
        select(FinancasCategory).where(
            FinancasCategory.id == category_id,
            FinancasCategory.workspace_id == workspace_id,
        )
    )
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria financeira não encontrada.")

    data = payload.model_dump(exclude_unset=True)
    next_code = str(data.get("code") if data.get("code") is not None else cat.code).strip()
    next_name = str(data.get("name") if data.get("name") is not None else cat.name).strip()
    if not next_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O nome da categoria financeira é obrigatório.",
        )
    raw_type = data.get("category_type")
    next_type = (
        ("income" if raw_type == "income" else "expense")
        if raw_type is not None
        else cat.category_type
    )
    next_parent_id = data["parent_id"] if "parent_id" in data else cat.parent_id

    await _validate_category_hierarchy(
        db,
        workspace_id,
        code=next_code,
        category_type=next_type,
        parent_id=next_parent_id,
        exclude_category_id=cat.id,
    )

    cat.code = next_code
    cat.name = next_name
    cat.category_type = next_type
    cat.parent_id = next_parent_id
    if "status" in data and data["status"] is not None:
        cat.status = bool(data["status"])
    if "description" in data:
        cat.description = (str(data["description"]).strip() or None) if data["description"] is not None else None

    await db.commit()
    enriched = await _build_enriched_categories(db, workspace_id)
    return next(item for item in enriched if item.id == cat.id)


async def delete_category(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
) -> dict[str, Any]:
    cat = await db.scalar(
        select(FinancasCategory).where(
            FinancasCategory.id == category_id,
            FinancasCategory.workspace_id == workspace_id,
        )
    )
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria financeira não encontrada.")

    children_count = await db.scalar(
        select(func.count(FinancasCategory.id)).where(
            FinancasCategory.workspace_id == workspace_id,
            FinancasCategory.parent_id == category_id,
        )
    )
    if int(children_count or 0) > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Não é possível excluir "{cat.name}" pois possui {children_count} subcategoria(s) vinculada(s). Exclua ou mova as subcategorias primeiro.',
        )

    linked_entries = await db.scalar(
        select(func.count(FinancasEntry.id)).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.category_id == category_id,
        )
    )
    linked_allocs = await db.scalar(
        select(func.count(FinancasEntryAllocation.id)).where(
            FinancasEntryAllocation.workspace_id == workspace_id,
            FinancasEntryAllocation.category_id == category_id,
        )
    )
    linked = int(linked_entries or 0) + int(linked_allocs or 0)
    if linked > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Não é possível excluir a categoria "{cat.name}" pois possui {linked} lançamento(s) vinculado(s). Você pode inativá-la.',
        )
    await db.delete(cat)
    await db.commit()
    return {"deleted": True, "message": "Categoria financeira removida com sucesso."}


# =============================================================================
# 3. CENTROS DE CUSTO (/app/financas/centros-de-custo)
# =============================================================================


async def list_cost_centers(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    q: str | None = None,
) -> list[FinancasCostCenterResponse]:
    await ensure_financas_defaults(db, workspace_id)

    stmt = select(FinancasCostCenter).where(FinancasCostCenter.workspace_id == workspace_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                FinancasCostCenter.code.ilike(like),
                FinancasCostCenter.name.ilike(like),
                FinancasCostCenter.description.ilike(like),
            )
        )
    stmt = stmt.order_by(FinancasCostCenter.code.asc(), FinancasCostCenter.name.asc())
    ccs = list((await db.scalars(stmt)).all())

    has_alloc_subq = exists(
        select(FinancasEntryAllocation.id).where(
            FinancasEntryAllocation.entry_id == FinancasEntry.id
        )
    )
    usage_stmt = (
        select(
            FinancasEntry.cost_center_id,
            FinancasEntry.entry_type,
            func.count(FinancasEntry.id),
            func.coalesce(func.sum(FinancasEntry.original_amount), 0.0),
        )
        .where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.status != "cancelled",
            FinancasEntry.cost_center_id.is_not(None),
            ~has_alloc_subq,
        )
        .group_by(FinancasEntry.cost_center_id, FinancasEntry.entry_type)
    )
    usage_rows = (await db.execute(usage_stmt)).all()
    cnt_map: dict[uuid.UUID, int] = {}
    exp_map: dict[uuid.UUID, float] = {}
    inc_map: dict[uuid.UUID, float] = {}

    for cc_id, entry_type, cnt, amt in usage_rows:
        if not cc_id:
            continue
        cnt_map[cc_id] = cnt_map.get(cc_id, 0) + int(cnt or 0)
        if entry_type == "receivable":
            inc_map[cc_id] = inc_map.get(cc_id, 0.0) + float(amt or 0.0)
        elif entry_type == "payable":
            exp_map[cc_id] = exp_map.get(cc_id, 0.0) + float(amt or 0.0)

    alloc_cc_stmt = (
        select(
            FinancasEntryAllocation.cost_center_id,
            FinancasEntry.entry_type,
            func.count(func.distinct(FinancasEntryAllocation.entry_id)),
            func.coalesce(func.sum(FinancasEntryAllocation.amount), 0.0),
        )
        .join(FinancasEntry, FinancasEntry.id == FinancasEntryAllocation.entry_id)
        .where(
            FinancasEntryAllocation.workspace_id == workspace_id,
            FinancasEntry.status != "cancelled",
            FinancasEntryAllocation.cost_center_id.is_not(None),
        )
        .group_by(FinancasEntryAllocation.cost_center_id, FinancasEntry.entry_type)
    )
    for cc_id, entry_type, cnt, amt in (await db.execute(alloc_cc_stmt)).all():
        if not cc_id:
            continue
        cnt_map[cc_id] = cnt_map.get(cc_id, 0) + int(cnt or 0)
        if entry_type == "receivable":
            inc_map[cc_id] = inc_map.get(cc_id, 0.0) + float(amt or 0.0)
        elif entry_type == "payable":
            exp_map[cc_id] = exp_map.get(cc_id, 0.0) + float(amt or 0.0)

    return [
        FinancasCostCenterResponse(
            id=cc.id,
            workspace_id=cc.workspace_id,
            code=cc.code,
            name=cc.name,
            status=cc.status,
            description=cc.description,
            entries_count=cnt_map.get(cc.id, 0),
            total_expenses=round(exp_map.get(cc.id, 0.0), 2),
            total_incomes=round(inc_map.get(cc.id, 0.0), 2),
        )
        for cc in ccs
    ]


async def create_cost_center(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasCostCenterCreate,
) -> FinancasCostCenterResponse:
    cc = FinancasCostCenter(
        workspace_id=workspace_id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        status=payload.status,
        description=(payload.description or "").strip() or None,
    )
    db.add(cc)
    await db.commit()
    await db.refresh(cc)
    return FinancasCostCenterResponse(
        id=cc.id,
        workspace_id=cc.workspace_id,
        code=cc.code,
        name=cc.name,
        status=cc.status,
        description=cc.description,
    )


async def update_cost_center(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    cost_center_id: uuid.UUID,
    payload: FinancasCostCenterUpdate,
) -> FinancasCostCenterResponse:
    cc = await db.scalar(
        select(FinancasCostCenter).where(
            FinancasCostCenter.id == cost_center_id,
            FinancasCostCenter.workspace_id == workspace_id,
        )
    )
    if not cc:
        raise HTTPException(status_code=404, detail="Centro de custo não encontrado.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(cc, field, val)
    await db.commit()
    await db.refresh(cc)
    return FinancasCostCenterResponse(
        id=cc.id,
        workspace_id=cc.workspace_id,
        code=cc.code,
        name=cc.name,
        status=cc.status,
        description=cc.description,
    )


async def delete_cost_center(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    cost_center_id: uuid.UUID,
) -> dict[str, Any]:
    cc = await db.scalar(
        select(FinancasCostCenter).where(
            FinancasCostCenter.id == cost_center_id,
            FinancasCostCenter.workspace_id == workspace_id,
        )
    )
    if not cc:
        raise HTTPException(status_code=404, detail="Centro de custo não encontrado.")

    linked_entries = await db.scalar(
        select(func.count(FinancasEntry.id)).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.cost_center_id == cost_center_id,
        )
    )
    linked_allocs = await db.scalar(
        select(func.count(FinancasEntryAllocation.id)).where(
            FinancasEntryAllocation.workspace_id == workspace_id,
            FinancasEntryAllocation.cost_center_id == cost_center_id,
        )
    )
    linked = int(linked_entries or 0) + int(linked_allocs or 0)
    if linked > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f'Não é possível excluir o centro de custo "{cc.name}" pois possui {linked} lançamento(s) vinculado(s).',
        )
    await db.delete(cc)
    await db.commit()
    return {"deleted": True, "message": "Centro de custo removido com sucesso."}


# =============================================================================
# 4. FAVORECIDOS, FORNECEDORES E CLIENTES (financas_parties + BrasilAPI + Conversa)
# =============================================================================


async def _resolve_party_or_person(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    party_or_person_id: uuid.UUID,
    *,
    provision_if_missing: bool = False,
    entry_type: str = "payable",
) -> FinancasParty | None:
    party = await db.scalar(
        select(FinancasParty).where(
            FinancasParty.id == party_or_person_id,
            FinancasParty.workspace_id == workspace_id,
        )
    )
    if party:
        return party
    if PessoasPerson is None:
        return None
    person = await db.scalar(
        select(PessoasPerson).where(
            PessoasPerson.id == party_or_person_id,
            PessoasPerson.workspace_id == workspace_id,
        )
    )
    if not person:
        return None
    _, resolved_party = await _resolve_person_party(
        db,
        workspace_id,
        person.id,
        provision_if_missing=provision_if_missing,
        entry_type=entry_type,
    )
    return resolved_party


async def list_parties(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    role: str | None = None,
    q: str | None = None,
) -> list[FinancasPartyResponse]:
    results: list[FinancasPartyResponse] = []
    all_linked_party_ids: set[uuid.UUID] = set()
    seen_docs: set[str] = set()

    q_clean = (q or "").strip()
    like = f"%{q_clean}%" if q_clean else None
    digits = "".join(c for c in q_clean if c.isdigit())

    if PessoasPerson is not None:
        linked_rows = (
            await db.scalars(
                select(PessoasPerson.financas_party_id).where(
                    PessoasPerson.workspace_id == workspace_id,
                    PessoasPerson.financas_party_id.is_not(None),
                )
            )
        ).all()
        all_linked_party_ids = {pid for pid in linked_rows if pid is not None}

        p_stmt = select(PessoasPerson).where(
            PessoasPerson.workspace_id == workspace_id,
            PessoasPerson.status == "active",
            PessoasPerson.is_trashed.is_(False),
        )
        if role == "supplier":
            p_stmt = p_stmt.where(PessoasPerson.is_supplier.is_(True))
        elif role == "customer":
            p_stmt = p_stmt.where(PessoasPerson.is_customer.is_(True))
        if like:
            conds = [
                unaccent_ilike(PessoasPerson.name, q_clean),
                unaccent_ilike(PessoasPerson.profile_name, q_clean),
                PessoasPerson.doc_num.ilike(like),
            ]
            if digits:
                conds.append(PessoasPerson.doc_num.ilike(f"%{digits}%"))
            p_stmt = p_stmt.where(or_(*conds))
        p_stmt = p_stmt.order_by(PessoasPerson.name.asc()).limit(50)
        persons = list((await db.scalars(p_stmt)).all())
        for person in persons:
            norm_doc = "".join(c for c in (person.doc_num or "") if c.isdigit())
            if norm_doc:
                seen_docs.add(norm_doc)
            resolved_id = person.financas_party_id or person.id
            display_name = (person.profile_name or person.name or "").strip()
            results.append(
                FinancasPartyResponse(
                    id=resolved_id,
                    workspace_id=person.workspace_id,
                    name=person.name,
                    trade_name=person.profile_name,
                    display_name=display_name,
                    person_type="PJ" if person.person_type == "PJ" else "PF",
                    document=person.doc_num,
                    is_supplier=bool(person.is_supplier),
                    is_customer=bool(person.is_customer),
                    phone=person.ct_whatsapp_phone
                    or person.ct_mobile_phone
                    or person.ct_landline_phone,
                    email=person.ct_main_email,
                    city=person.addr_city,
                    uf=person.addr_state,
                    status=True,
                    source="person",
                    person_id=person.id,
                    party_id=person.financas_party_id,
                )
            )

    remaining = max(0, 50 - len(results))
    if remaining > 0:
        stmt = select(FinancasParty).where(
            FinancasParty.workspace_id == workspace_id,
            FinancasParty.status.is_(True),
        )
        if all_linked_party_ids:
            stmt = stmt.where(FinancasParty.id.not_in(list(all_linked_party_ids)))
        if role == "supplier":
            stmt = stmt.where(FinancasParty.is_supplier.is_(True))
        elif role == "customer":
            stmt = stmt.where(FinancasParty.is_customer.is_(True))
        if like:
            conds = [
                unaccent_ilike(FinancasParty.name, q_clean),
                unaccent_ilike(FinancasParty.trade_name, q_clean),
                FinancasParty.document.ilike(like),
            ]
            if digits:
                conds.append(FinancasParty.document.ilike(f"%{digits}%"))
            stmt = stmt.where(or_(*conds))
        stmt = stmt.order_by(FinancasParty.name.asc()).limit(50)
        parties = list((await db.scalars(stmt)).all())
        for p in parties:
            norm_doc = "".join(c for c in (p.document or "") if c.isdigit())
            if norm_doc and norm_doc in seen_docs:
                continue
            results.append(
                FinancasPartyResponse(
                    id=p.id,
                    workspace_id=p.workspace_id,
                    name=p.name,
                    trade_name=p.trade_name,
                    display_name=p.trade_name or p.name,
                    person_type=p.person_type,
                    document=p.document,
                    is_supplier=p.is_supplier,
                    is_customer=p.is_customer,
                    phone=p.phone,
                    email=p.email,
                    city=p.city,
                    uf=p.uf,
                    status=p.status,
                    source="party",
                    person_id=None,
                    party_id=p.id,
                )
            )
            if len(results) >= 50:
                break

    results.sort(key=lambda item: (item.display_name or item.name).lower())
    return results[:50]


async def create_party(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasPartyCreate,
) -> FinancasPartyResponse:
    digits = "".join(c for c in (payload.document or "") if c.isdigit())
    name = payload.name.strip()
    trade_name = (payload.trade_name or "").strip() or None
    city = (payload.city or "").strip() or None
    uf = (payload.uf or "").strip() or None
    phone = (payload.phone or "").strip() or None
    email = (payload.email or "").strip() or None
    person_type = "PF" if len(digits) == 11 else ("PJ" if len(digits) == 14 else payload.person_type)

    # Enriquecimento automático via BrasilAPI quando CNPJ de 14 dígitos for informado
    if len(digits) == 14 and payload.enrich_cnpj:
        try:
            cnpj_info = await lookup_cnpj(digits)
            if cnpj_info.razao_social and (not name or name == digits):
                name = cnpj_info.razao_social
            if cnpj_info.nome_fantasia and not trade_name:
                trade_name = cnpj_info.nome_fantasia
            if cnpj_info.municipio and not city:
                city = cnpj_info.municipio
            if cnpj_info.uf and not uf:
                uf = cnpj_info.uf
            if cnpj_info.ddd_telefone_1 and not phone:
                phone = cnpj_info.ddd_telefone_1
            if cnpj_info.email and not email:
                email = cnpj_info.email
        except Exception:
            pass

    party = FinancasParty(
        workspace_id=workspace_id,
        name=name,
        trade_name=trade_name,
        person_type=person_type,
        document=digits or payload.document,
        is_supplier=payload.is_supplier,
        is_customer=payload.is_customer,
        phone=phone,
        email=email,
        city=city,
        uf=uf,
        status=True,
    )
    db.add(party)
    await db.commit()
    await db.refresh(party)
    return FinancasPartyResponse(
        id=party.id,
        workspace_id=party.workspace_id,
        name=party.name,
        trade_name=party.trade_name,
        display_name=party.trade_name or party.name,
        person_type=party.person_type,
        document=party.document,
        is_supplier=party.is_supplier,
        is_customer=party.is_customer,
        phone=party.phone,
        email=party.email,
        city=party.city,
        uf=party.uf,
        status=party.status,
    )


async def sync_parties_from_conversa(
    db: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[str, Any]:
    """Importa contatos do App Conversa como Clientes/Favorecidos no App Finanças sem duplicar."""
    contacts = list(
        (
            await db.scalars(
                select(ConversaContact)
                .where(ConversaContact.workspace_id == workspace_id)
                .limit(250)
            )
        ).all()
    )
    existing_parties = list(
        (
            await db.scalars(
                select(FinancasParty).where(FinancasParty.workspace_id == workspace_id)
            )
        ).all()
    )
    existing_names = {p.name.lower() for p in existing_parties}
    existing_phones = {p.phone for p in existing_parties if p.phone}

    imported = 0
    for c in contacts:
        cname = (c.name or "").strip()
        if not cname or cname.lower() in existing_names:
            continue
        if c.phone and c.phone in existing_phones:
            continue
        ficha = c.ficha if isinstance(c.ficha, dict) else {}
        doc = ficha.get("cnpj") or ficha.get("cpf") or None
        party = FinancasParty(
            workspace_id=workspace_id,
            name=ficha.get("razao_social") or cname,
            trade_name=ficha.get("nome_fantasia") or None,
            person_type="PJ" if ficha.get("cnpj") else "PF",
            document=doc,
            is_supplier=False,
            is_customer=True,
            phone=c.phone,
            city=ficha.get("municipio") or None,
            uf=ficha.get("uf") or None,
            status=True,
        )
        db.add(party)
        existing_names.add(cname.lower())
        if c.phone:
            existing_phones.add(c.phone)
        imported += 1

    await db.commit()
    return {
        "imported_count": imported,
        "message": f"{imported} contato(s) sincronizado(s) do Conversa para o Finanças.",
    }


async def create_tag(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasTagCreate,
) -> FinancasTagResponse:
    tag = FinancasTag(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        color=payload.color or "#FC6714",
        status=payload.status,
    )
    db.add(tag)
    await db.commit()
    await db.refresh(tag)
    return FinancasTagResponse(id=tag.id, name=tag.name, color=tag.color, status=tag.status)


# =============================================================================
# 5. DEPENDÊNCIAS DE FORMULÁRIO & RECALCULO DE SALDOS DE TÍTULOS
# =============================================================================


async def get_form_dependencies(
    db: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[str, Any]:
    await ensure_financas_defaults(db, workspace_id)
    accounts_ov = await list_accounts_overview(db, workspace_id)
    categories = await list_categories(db, workspace_id)
    cost_centers = await list_cost_centers(db, workspace_id)
    parties = await list_parties(db, workspace_id)
    pms = list(
        (
            await db.scalars(
                select(FinancasPaymentMethod)
                .where(
                    FinancasPaymentMethod.workspace_id == workspace_id,
                    FinancasPaymentMethod.status.is_(True),
                )
                .order_by(FinancasPaymentMethod.name.asc())
            )
        ).all()
    )
    tags = list(
        (
            await db.scalars(
                select(FinancasTag)
                .where(
                    FinancasTag.workspace_id == workspace_id,
                    FinancasTag.status.is_(True),
                )
                .order_by(FinancasTag.name.asc())
            )
        ).all()
    )
    return {
        "accounts": [a.model_dump(mode="json") for a in accounts_ov.rows],
        "categories": [c.model_dump(mode="json") for c in categories],
        "cost_centers": [cc.model_dump(mode="json") for cc in cost_centers],
        "parties": [p.model_dump(mode="json") for p in parties],
        "payment_methods": [{"id": str(pm.id), "name": pm.name} for pm in pms],
        "tags": [{"id": str(t.id), "name": t.name, "color": t.color} for t in tags],
    }


async def _recalculate_entry_totals(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry: FinancasEntry,
) -> None:
    settlements = list(
        (
            await db.scalars(
                select(FinancasSettlement)
                .where(
                    FinancasSettlement.workspace_id == workspace_id,
                    FinancasSettlement.entry_id == entry.id,
                )
                .order_by(FinancasSettlement.settlement_date.asc())
            )
        ).all()
    )
    sum_principal = sum(float(s.principal_amount or 0.0) for s in settlements)
    sum_interest = sum(float(s.interest_amount or 0.0) for s in settlements)
    sum_discount = sum(float(s.discount_amount or 0.0) for s in settlements)
    sum_fee = sum(float(s.fee_amount or 0.0) for s in settlements)
    sum_net = sum(float(s.net_amount or 0.0) for s in settlements)
    last_date = settlements[-1].settlement_date if settlements else None

    if entry.status == "cancelled":
        entry.discount_amount = round(sum_discount, 2)
        entry.interest_amount = round(sum_interest, 2)
        entry.fee_amount = round(sum_fee, 2)
        entry.paid_amount = round(sum_net, 2)
        entry.balance_amount = 0.0
        entry.last_settlement_date = last_date
        return

    original = float(entry.original_amount or 0.0)
    balance = max(0.0, round(original - sum_principal, 2))
    if balance <= 0.009 and len(settlements) > 0:
        balance = 0.0
        new_status = "paid"
    elif sum_net > 0.009 or sum_principal > 0.009:
        new_status = "partial"
    else:
        new_status = "pending"

    entry.discount_amount = round(sum_discount, 2)
    entry.interest_amount = round(sum_interest, 2)
    entry.fee_amount = round(sum_fee, 2)
    entry.paid_amount = round(sum_net, 2)
    entry.balance_amount = balance
    entry.status = new_status
    entry.last_settlement_date = last_date


# =============================================================================
# 6. CONTAS A PAGAR & CONTAS A RECEBER (/app/financas/contas-a-pagar | contas-a-receber)
# =============================================================================


async def _validate_and_normalize_allocations(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    original_amount: float,
    allocations: list[FinancasEntryAllocationInput] | None,
) -> tuple[list[dict[str, Any]], uuid.UUID | None, uuid.UUID | None]:
    """Valida linhas de rateio múltiplo, garante categorias-folha e soma igual ao valor original."""
    if not allocations:
        return [], None, None

    total_expected = round(float(original_amount or 0.0), 2)
    if total_expected <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O valor do título deve ser positivo para aplicar rateio.",
        )

    normalized: list[dict[str, Any]] = []
    seen_categories: set[uuid.UUID] = set()
    sum_amount = 0.0

    for idx, item in enumerate(allocations, start=1):
        amt = round(float(item.amount or 0.0), 2)
        if amt <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Linha {idx} do rateio deve possuir valor maior que zero.",
            )
        if item.category_id is None and item.cost_center_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Linha {idx} do rateio deve informar ao menos uma categoria ou um centro de custo.",
            )
        if item.category_id is not None and item.category_id not in seen_categories:
            await _assert_leaf_category(db, workspace_id, item.category_id)
            seen_categories.add(item.category_id)
        if item.cost_center_id is not None:
            cc_exists = await db.scalar(
                select(FinancasCostCenter.id).where(
                    FinancasCostCenter.id == item.cost_center_id,
                    FinancasCostCenter.workspace_id == workspace_id,
                )
            )
            if not cc_exists:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Centro de custo da linha {idx} do rateio não encontrado.",
                )

        pct = (
            round(float(item.percentage), 4)
            if item.percentage is not None
            else round((amt / total_expected) * 100.0, 4)
        )
        sum_amount = round(sum_amount + amt, 2)
        normalized.append(
            {
                "category_id": item.category_id,
                "cost_center_id": item.cost_center_id,
                "amount": amt,
                "percentage": pct,
                "observations": (item.observations or "").strip() or None,
            }
        )

    if abs(sum_amount - total_expected) > 0.02:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"A soma do rateio (R$ {sum_amount:.2f}) deve ser igual ao valor do título "
                f"(R$ {total_expected:.2f})."
            ),
        )

    primary = max(normalized, key=lambda row: row["amount"])
    return normalized, primary["category_id"], primary["cost_center_id"]


def _scale_allocations_for_amount(
    normalized: list[dict[str, Any]],
    target_amount: float,
) -> list[dict[str, Any]]:
    """Escala proporcionalmente um rateio validado para o valor de uma parcela específica."""
    if not normalized:
        return []
    total_base = sum(float(item["amount"]) for item in normalized) or 1.0
    target = round(float(target_amount), 2)
    scaled: list[dict[str, Any]] = []
    acc = 0.0
    for idx, item in enumerate(normalized):
        ratio = float(item["amount"]) / total_base
        if idx == len(normalized) - 1:
            part_amt = round(target - acc, 2)
        else:
            part_amt = round(target * ratio, 2)
            acc = round(acc + part_amt, 2)
        pct = round((part_amt / target) * 100.0, 4) if target > 0 else 0.0
        scaled.append(
            {
                "category_id": item["category_id"],
                "cost_center_id": item["cost_center_id"],
                "amount": part_amt,
                "percentage": pct,
                "observations": item["observations"],
            }
        )
    return scaled


async def _load_allocations_by_entry(
    db: AsyncSession,
    entry_ids: list[uuid.UUID],
    cat_map: dict[uuid.UUID, dict[str, Any]],
    cc_map: dict[uuid.UUID, dict[str, Any]],
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    if not entry_ids:
        return {}
    rows = list(
        (
            await db.scalars(
                select(FinancasEntryAllocation)
                .where(FinancasEntryAllocation.entry_id.in_(entry_ids))
                .order_by(FinancasEntryAllocation.amount.desc(), FinancasEntryAllocation.created_at.asc())
            )
        ).all()
    )
    by_entry: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for row in rows:
        cat_info = cat_map.get(row.category_id) if row.category_id else None
        cc_info = cc_map.get(row.cost_center_id) if row.cost_center_id else None
        by_entry.setdefault(row.entry_id, []).append(
            {
                "id": str(row.id),
                "category_id": str(row.category_id) if row.category_id else None,
                "category_code": cat_info["code"] if cat_info else None,
                "category_name": cat_info["name"] if cat_info else None,
                "cost_center_id": str(row.cost_center_id) if row.cost_center_id else None,
                "cost_center_code": cc_info["code"] if cc_info else None,
                "cost_center_name": cc_info["name"] if cc_info else None,
                "amount": round(float(row.amount or 0.0), 2),
                "percentage": round(float(row.percentage), 2) if row.percentage is not None else None,
                "observations": row.observations,
            }
        )
    return by_entry


def _category_filter_clause(workspace_id: uuid.UUID, cat_ids: list[uuid.UUID]) -> Any:
    return or_(
        FinancasEntry.category_id.in_(cat_ids),
        FinancasEntry.id.in_(
            select(FinancasEntryAllocation.entry_id).where(
                FinancasEntryAllocation.workspace_id == workspace_id,
                FinancasEntryAllocation.category_id.in_(cat_ids),
            )
        ),
    )


def _cost_center_filter_clause(workspace_id: uuid.UUID, cost_center_id: uuid.UUID) -> Any:
    return or_(
        FinancasEntry.cost_center_id == cost_center_id,
        FinancasEntry.id.in_(
            select(FinancasEntryAllocation.entry_id).where(
                FinancasEntryAllocation.workspace_id == workspace_id,
                FinancasEntryAllocation.cost_center_id == cost_center_id,
            )
        ),
    )


async def _build_entry_rows(
    db: AsyncSession,
    entries: list[FinancasEntry],
    deps: dict[str, Any],
    today_iso: str,
) -> list[dict[str, Any]]:
    cat_map = {uuid.UUID(c["id"]): c for c in deps["categories"]}
    cc_map = {uuid.UUID(cc["id"]): cc for cc in deps["cost_centers"]}
    acc_map = {uuid.UUID(a["id"]): a for a in deps["accounts"]}
    pm_map = {uuid.UUID(pm["id"]): pm for pm in deps["payment_methods"]}

    entry_ids = [e.id for e in entries]
    allocations_by_entry = await _load_allocations_by_entry(db, entry_ids, cat_map, cc_map)

    # Mapa batched de contrapartes de transferências (evita N+1)
    transfer_groups = sorted(
        {
            e.recurrence_group_id
            for e in entries
            if e.entry_type in ("transfer_out", "transfer_in") and e.recurrence_group_id
        }
    )
    transfer_counterparts: dict[tuple[str, str], tuple[uuid.UUID | None, str | None]] = {}
    if transfer_groups:
        siblings = list(
            (
                await db.scalars(
                    select(FinancasEntry).where(
                        FinancasEntry.recurrence_group_id.in_(transfer_groups),
                        FinancasEntry.entry_type.in_(("transfer_out", "transfer_in")),
                    )
                )
            ).all()
        )
        for sib in siblings:
            if not sib.recurrence_group_id:
                continue
            sib_acc = acc_map.get(sib.account_id) if sib.account_id else None
            transfer_counterparts[(sib.recurrence_group_id, sib.entry_type)] = (
                sib.account_id,
                sib_acc["name"] if sib_acc else None,
            )

    settlements_by_entry: dict[uuid.UUID, list[dict[str, Any]]] = {}
    if entry_ids:
        s_rows = list(
            (
                await db.scalars(
                    select(FinancasSettlement)
                    .where(FinancasSettlement.entry_id.in_(entry_ids))
                    .order_by(FinancasSettlement.settlement_date.desc())
                )
            ).all()
        )
        for s in s_rows:
            acc_info = acc_map.get(s.account_id)
            pm_info = pm_map.get(s.payment_method_id) if s.payment_method_id else None
            settlements_by_entry.setdefault(s.entry_id, []).append(
                {
                    "id": str(s.id),
                    "entry_id": str(s.entry_id),
                    "account_id": str(s.account_id),
                    "account_name": acc_info["name"] if acc_info else "Conta Financeira",
                    "payment_method_id": str(s.payment_method_id) if s.payment_method_id else None,
                    "payment_method_name": pm_info["name"] if pm_info else "--",
                    "settlement_date": s.settlement_date,
                    "principal_amount": round(float(s.principal_amount or 0), 2),
                    "interest_amount": round(float(s.interest_amount or 0), 2),
                    "discount_amount": round(float(s.discount_amount or 0), 2),
                    "fee_amount": round(float(s.fee_amount or 0), 2),
                    "net_amount": round(float(s.net_amount or 0), 2),
                    "document_ref": s.document_ref,
                    "observations": s.observations,
                }
            )

    rows: list[dict[str, Any]] = []
    for e in entries:
        cat_info = cat_map.get(e.category_id) if e.category_id else None
        cc_info = cc_map.get(e.cost_center_id) if e.cost_center_id else None
        acc_info = acc_map.get(e.account_id) if e.account_id else None
        pm_info = pm_map.get(e.payment_method_id) if e.payment_method_id else None
        is_overdue = e.status in ("pending", "partial") and e.due_date < today_iso
        is_due_today = e.status in ("pending", "partial") and e.due_date == today_iso
        cp_acc_id: uuid.UUID | None = None
        cp_acc_name: str | None = None
        if e.entry_type in ("transfer_out", "transfer_in") and e.recurrence_group_id:
            opp = "transfer_in" if e.entry_type == "transfer_out" else "transfer_out"
            cp_acc_id, cp_acc_name = transfer_counterparts.get(
                (e.recurrence_group_id, opp), (None, None)
            )

        rows.append(
            {
                "id": str(e.id),
                "code": e.code,
                "entry_type": e.entry_type,
                "description": e.description,
                "document_number": e.document_number,
                "party_id": str(e.party_id) if e.party_id else None,
                "party_name": e.party_name or "Não vinculado",
                "party_document": e.party_document,
                "category_id": str(e.category_id) if e.category_id else None,
                "category_code": cat_info["code"] if cat_info else None,
                "category_name": cat_info["name"] if cat_info else None,
                "cost_center_id": str(e.cost_center_id) if e.cost_center_id else None,
                "cost_center_code": cc_info["code"] if cc_info else None,
                "cost_center_name": cc_info["name"] if cc_info else None,
                "account_id": str(e.account_id) if e.account_id else None,
                "account_name": acc_info["name"] if acc_info else None,
                "account_color": acc_info["color"] if acc_info else "#06064D",
                "counterpart_account_id": str(cp_acc_id) if cp_acc_id else None,
                "counterpart_account_name": cp_acc_name,
                "payment_method_id": str(e.payment_method_id) if e.payment_method_id else None,
                "payment_method_name": pm_info["name"] if pm_info else None,
                "competence_date": e.competence_date,
                "due_date": e.due_date,
                "original_amount": round(float(e.original_amount or 0), 2),
                "discount_amount": round(float(e.discount_amount or 0), 2),
                "interest_amount": round(float(e.interest_amount or 0), 2),
                "fee_amount": round(float(e.fee_amount or 0), 2),
                "paid_amount": round(float(e.paid_amount or 0), 2),
                "balance_amount": round(float(e.balance_amount or 0), 2),
                "status": e.status,
                "is_overdue": is_overdue,
                "is_due_today": is_due_today,
                "last_settlement_date": e.last_settlement_date,
                "recurrence_type": e.recurrence_type,
                "recurrence_frequency": e.recurrence_frequency,
                "recurrence_group_id": e.recurrence_group_id,
                "installment_number": e.installment_number,
                "installment_total": e.installment_total,
                "tags": e.tags_json or [],
                "observations": e.observations,
                "external_source": e.external_source,
                "external_metadata": e.external_metadata_json or {},
                "allocations": allocations_by_entry.get(e.id, []),
                "allocations_count": len(allocations_by_entry.get(e.id, [])),
                "has_allocations": len(allocations_by_entry.get(e.id, [])) > 0,
                "has_multiple_allocations": len(allocations_by_entry.get(e.id, [])) > 1,
                "settlements": settlements_by_entry.get(e.id, []),
                "settlements_count": len(settlements_by_entry.get(e.id, [])),
            }
        )
    return rows


async def _resolve_person_party(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    *,
    provision_if_missing: bool = False,
    entry_type: str = "receivable",
) -> tuple[Any, FinancasParty | None]:
    if PessoasPerson is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Módulo de Pessoas indisponível neste ambiente.",
        )
    person = await db.scalar(
        select(PessoasPerson).where(
            PessoasPerson.id == person_id,
            PessoasPerson.workspace_id == workspace_id,
        )
    )
    if not person:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pessoa não encontrada.",
        )

    party: FinancasParty | None = None
    if person.financas_party_id:
        party = await db.scalar(
            select(FinancasParty).where(
                FinancasParty.id == person.financas_party_id,
                FinancasParty.workspace_id == workspace_id,
            )
        )
    if not party and person.doc_num:
        party = await db.scalar(
            select(FinancasParty).where(
                FinancasParty.workspace_id == workspace_id,
                FinancasParty.document == person.doc_num,
            )
        )
        if party and provision_if_missing:
            person.financas_party_id = party.id

    if not party and provision_if_missing:
        party = FinancasParty(
            workspace_id=workspace_id,
            name=person.name[:160],
            trade_name=(person.profile_name or person.name)[:160],
            person_type="PJ" if person.person_type == "PJ" else "PF",
            document=person.doc_num,
            is_customer=bool(person.is_customer or entry_type == "receivable"),
            is_supplier=bool(person.is_supplier or entry_type == "payable"),
            phone=person.ct_whatsapp_phone or person.ct_mobile_phone or person.ct_landline_phone,
            email=person.ct_main_email,
            city=person.addr_city,
            uf=person.addr_state,
            status=person.status == "active" and not person.is_trashed,
        )
        db.add(party)
        await db.flush()
        person.financas_party_id = party.id

    return person, party


async def get_person_financial_overview(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    summary_only: bool = False,
) -> FinancasPersonOverviewResponse:
    _, party = await _resolve_person_party(
        db,
        workspace_id,
        person_id,
        provision_if_missing=False,
    )
    today_iso = date.today().isoformat()

    all_entries: list[FinancasEntry] = []
    if party is not None:
        all_entries = list(
            (
                await db.scalars(
                    select(FinancasEntry).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.party_id == party.id,
                        FinancasEntry.entry_type.in_(("receivable", "payable")),
                        FinancasEntry.status != "cancelled",
                    )
                )
            ).all()
        )

    open_receivable = 0.0
    open_payable = 0.0
    overdue_count = 0
    overdue_amount = 0.0
    paid_total = 0.0

    for entry in all_entries:
        paid_total += float(entry.paid_amount or 0)
        if entry.status in ("pending", "partial"):
            bal = float(entry.balance_amount or 0)
            if entry.entry_type == "receivable":
                open_receivable += bal
            else:
                open_payable += bal
            if entry.due_date < today_iso:
                overdue_count += 1
                overdue_amount += bal

    kpis = FinancasPersonKpis(
        open_receivable=round(open_receivable, 2),
        open_payable=round(open_payable, 2),
        overdue_count=overdue_count,
        overdue_amount=round(overdue_amount, 2),
        paid_total=round(paid_total, 2),
        total_count=len(all_entries),
    )

    if summary_only:
        return FinancasPersonOverviewResponse(
            person_id=person_id,
            party_id=party.id if party else None,
            party_name=(party.trade_name or party.name) if party else None,
            kpis=kpis,
            entries=[],
            deps={},
        )

    deps = await get_form_dependencies(db, workspace_id)
    open_entries = sorted(
        [e for e in all_entries if e.status in ("pending", "partial")],
        key=lambda e: (0 if e.due_date < today_iso else 1, e.due_date),
    )
    paid_entries = sorted(
        [e for e in all_entries if e.status == "paid"],
        key=lambda e: e.due_date,
        reverse=True,
    )
    rows = await _build_entry_rows(db, [*open_entries, *paid_entries], deps, today_iso)
    return FinancasPersonOverviewResponse(
        person_id=person_id,
        party_id=party.id if party else None,
        party_name=(party.trade_name or party.name) if party else None,
        kpis=kpis,
        entries=rows,
        deps=deps,
    )


async def create_person_entry(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    payload: FinancasPersonEntryCreate,
) -> dict[str, Any]:
    entry_type = "receivable" if payload.entry_type == "receivable" else "payable"
    person, party = await _resolve_person_party(
        db,
        workspace_id,
        person_id,
        provision_if_missing=True,
        entry_type=entry_type,
    )
    if party is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao provisionar favorecido financeiro.",
        )
    if entry_type == "receivable" and not person.is_customer:
        person.is_customer = True
    elif entry_type == "payable" and not person.is_supplier:
        person.is_supplier = True

    entry_payload = FinancasEntryCreate(
        entry_type=entry_type,
        description=payload.description,
        document_number=payload.document_number,
        party_id=party.id,
        party_name=(party.trade_name or party.name),
        party_document=party.document,
        category_id=payload.category_id,
        cost_center_id=payload.cost_center_id,
        allocations=payload.allocations,
        account_id=payload.account_id,
        payment_method_id=payload.payment_method_id,
        competence_date=payload.competence_date,
        due_date=payload.due_date,
        original_amount=payload.original_amount,
        recurrence_type=payload.recurrence_type,
        recurrence_frequency=payload.recurrence_frequency,
        installment_total=payload.installment_total,
        installment_value_mode=payload.installment_value_mode,
        tag_ids=payload.tag_ids,
        observations=payload.observations,
        settle_now=payload.settle_now,
        settlement_date=payload.settlement_date,
    )
    return await create_entry(db, workspace_id, entry_payload)


async def list_entries(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry_type: str = "payable",
    period: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    status_tab: str = "all",
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    party_id: uuid.UUID | None = None,
    q: str | None = None,
) -> FinancasEntriesListResponse:
    await ensure_financas_defaults(db, workspace_id)
    resolved_period, date_from, date_to = _resolve_period_bounds(period, date_from, date_to)
    today_iso = date.today().isoformat()
    et = (entry_type or "payable").strip().lower()

    stmt = select(FinancasEntry).where(
        FinancasEntry.workspace_id == workspace_id,
        FinancasEntry.due_date >= date_from,
        FinancasEntry.due_date <= date_to,
    )
    if et == "all":
        if account_id:
            stmt = stmt.where(
                FinancasEntry.entry_type.in_(
                    ("payable", "receivable", "transfer_out", "transfer_in")
                )
            )
        else:
            stmt = stmt.where(
                FinancasEntry.entry_type.in_(("payable", "receivable", "transfer_out"))
            )
    elif et == "transfers":
        if account_id:
            stmt = stmt.where(
                FinancasEntry.entry_type.in_(("transfer_out", "transfer_in"))
            )
        else:
            stmt = stmt.where(FinancasEntry.entry_type == "transfer_out")
    elif et == "recurring":
        stmt = stmt.where(
            FinancasEntry.entry_type.in_(("payable", "receivable")),
            FinancasEntry.recurrence_type.in_(("recurring", "installment")),
        )
    else:
        stmt = stmt.where(FinancasEntry.entry_type == et)
    if account_id:
        stmt = stmt.where(FinancasEntry.account_id == account_id)
    if category_id:
        cat_ids = await _get_category_descendant_ids(db, workspace_id, category_id)
        stmt = stmt.where(_category_filter_clause(workspace_id, cat_ids))
    if cost_center_id:
        stmt = stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
    if party_id:
        resolved_party = await _resolve_party_or_person(
            db,
            workspace_id,
            party_id,
            provision_if_missing=False,
        )
        if resolved_party:
            stmt = stmt.where(FinancasEntry.party_id == resolved_party.id)
        else:
            stmt = stmt.where(FinancasEntry.id.is_(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                FinancasEntry.description.ilike(like),
                FinancasEntry.code.ilike(like),
                FinancasEntry.document_number.ilike(like),
                FinancasEntry.party_name.ilike(like),
            )
        )

    stmt = stmt.order_by(FinancasEntry.due_date.asc(), FinancasEntry.created_at.desc())
    all_period_entries = list((await db.scalars(stmt)).all())
    active_entries = [e for e in all_period_entries if e.status != "cancelled"]
    cancelled_entries = [e for e in all_period_entries if e.status == "cancelled"]

    # Métricas antes do filtro de aba de status (sobre títulos ativos)
    total_count = len(active_entries)
    total_amount = round(
        sum(
            float(e.original_amount or 0) + float(e.interest_amount or 0) - float(e.discount_amount or 0)
            for e in active_entries
        ),
        2,
    )
    paid_amount = round(sum(float(e.paid_amount or 0) for e in active_entries), 2)
    open_amount = round(sum(float(e.balance_amount or 0) for e in active_entries), 2)
    overdue_entries = [
        e for e in active_entries if e.status in ("pending", "partial") and e.due_date < today_iso
    ]
    due_today_entries = [
        e for e in active_entries if e.status in ("pending", "partial") and e.due_date == today_iso
    ]
    pending_count = sum(1 for e in active_entries if e.status == "pending")
    partial_count = sum(1 for e in active_entries if e.status == "partial")
    paid_count = sum(1 for e in active_entries if e.status == "paid")

    # Filtra pela aba ativa
    if status_tab == "open":
        filtered_entries = [e for e in active_entries if e.status in ("pending", "partial")]
    elif status_tab == "overdue":
        filtered_entries = overdue_entries
    elif status_tab == "due_today":
        filtered_entries = due_today_entries
    elif status_tab == "partial":
        filtered_entries = [e for e in active_entries if e.status == "partial"]
    elif status_tab == "paid":
        filtered_entries = [e for e in active_entries if e.status == "paid"]
    elif status_tab == "cancelled":
        filtered_entries = cancelled_entries
    else:
        filtered_entries = active_entries

    deps = await get_form_dependencies(db, workspace_id)
    rows = await _build_entry_rows(db, filtered_entries, deps, today_iso)

    return FinancasEntriesListResponse(
        rows=rows,
        metrics={
            "total_count": total_count,
            "total_amount": total_amount,
            "paid_amount": paid_amount,
            "open_amount": open_amount,
            "overdue_amount": round(sum(float(x.balance_amount or 0) for x in overdue_entries), 2),
            "overdue_count": len(overdue_entries),
            "due_today_amount": round(sum(float(x.balance_amount or 0) for x in due_today_entries), 2),
            "due_today_count": len(due_today_entries),
            "pending_count": pending_count,
            "partial_count": partial_count,
            "paid_count": paid_count,
            "open_count": pending_count + partial_count,
            "cancelled_count": len(cancelled_entries),
        },
        filters={
            "entry_type": et,
            "period": resolved_period,
            "date_from": date_from,
            "date_to": date_to,
            "status_tab": status_tab,
            "account_id": str(account_id) if account_id else None,
            "category_id": str(category_id) if category_id else None,
            "cost_center_id": str(cost_center_id) if cost_center_id else None,
            "party_id": str(party_id) if party_id else None,
            "q": q or "",
        },
        deps=deps,
    )


async def create_entry(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasEntryCreate,
) -> dict[str, Any]:
    await ensure_financas_defaults(db, workspace_id)
    normalized_allocs: list[dict[str, Any]] = []
    entry_category_id = payload.category_id
    entry_cost_center_id = payload.cost_center_id
    if payload.allocations:
        normalized_allocs, primary_cat_id, primary_cc_id = await _validate_and_normalize_allocations(
            db,
            workspace_id,
            float(payload.original_amount),
            payload.allocations,
        )
        entry_category_id = primary_cat_id
        entry_cost_center_id = primary_cc_id
    else:
        await _assert_leaf_category(db, workspace_id, payload.category_id)
    entry_type = "receivable" if payload.entry_type == "receivable" else "payable"

    resolved_party_id: uuid.UUID | None = None
    party_name = (payload.party_name or "").strip() or None
    party_document = (payload.party_document or "").strip() or None
    if payload.party_id:
        party = await _resolve_party_or_person(
            db,
            workspace_id,
            payload.party_id,
            provision_if_missing=True,
            entry_type=entry_type,
        )
        if party:
            resolved_party_id = party.id
            party_name = party.trade_name or party.name
            party_document = party.document
            if entry_type == "payable" and not party.is_supplier:
                party.is_supplier = True
            elif entry_type == "receivable" and not party.is_customer:
                party.is_customer = True

    tags_resolved: list[dict[str, Any]] = []
    if payload.tag_ids:
        all_tags = list(
            (
                await db.scalars(
                    select(FinancasTag).where(FinancasTag.workspace_id == workspace_id)
                )
            ).all()
        )
        tag_lookup = {str(t.id): {"id": str(t.id), "name": t.name, "color": t.color} for t in all_tags}
        tags_resolved = [tag_lookup[tid] for tid in payload.tag_ids if tid in tag_lookup]

    due_date_str = payload.due_date[:10]
    comp_date_str = (payload.competence_date or due_date_str)[:10]
    rec_type = payload.recurrence_type if payload.recurrence_type in ("single", "installment", "recurring") else "single"
    rec_freq = payload.recurrence_frequency if payload.recurrence_frequency in ("weekly", "biweekly", "monthly", "yearly") else "monthly"
    total_occ = 1 if rec_type == "single" else max(2, min(60, int(payload.installment_total or 2)))

    base_amount = round(float(payload.original_amount), 2)
    amounts: list[float] = []
    if rec_type == "installment" and payload.installment_value_mode == "divide" and total_occ > 1:
        parcel = round(int((base_amount / total_occ) * 100) / 100.0, 2)
        remainder = round(base_amount - (parcel * total_occ), 2)
        for idx in range(total_occ):
            amounts.append(round(parcel + remainder, 2) if idx == 0 else parcel)
    else:
        amounts = [base_amount for _ in range(total_occ)]

    prefix = "CP" if entry_type == "payable" else "CR"
    group_id = (
        f"GRP-{prefix}-{datetime.now().strftime('%y%m%d%H%M')}-{random.randint(10, 99)}"
        if total_occ > 1
        else None
    )

    created_entries: list[FinancasEntry] = []
    for idx in range(total_occ):
        step_freq = "monthly" if rec_type == "installment" else rec_freq
        item_due = _advance_date_iso(due_date_str, idx, step_freq)
        item_comp = _advance_date_iso(comp_date_str, idx, step_freq)
        item_amt = amounts[idx]
        item_desc = (
            f"{payload.description.strip()} ({idx + 1}/{total_occ})"[:220]
            if total_occ > 1
            else payload.description.strip()[:220]
        )
        ym = item_due[:7].replace("-", "")
        code = f"{prefix}-{ym}-{random.randint(1000, 9999)}"

        entry = FinancasEntry(
            workspace_id=workspace_id,
            code=code,
            entry_type=entry_type,
            description=item_desc,
            document_number=(payload.document_number or "").strip() or None,
            party_id=resolved_party_id,
            party_name=party_name,
            party_document=party_document,
            category_id=entry_category_id,
            cost_center_id=entry_cost_center_id,
            account_id=payload.account_id,
            payment_method_id=payload.payment_method_id,
            competence_date=item_comp,
            due_date=item_due,
            original_amount=item_amt,
            discount_amount=0.0,
            interest_amount=0.0,
            paid_amount=0.0,
            balance_amount=item_amt,
            status="pending",
            recurrence_type=rec_type,
            recurrence_frequency=None if rec_type == "single" else step_freq,
            recurrence_group_id=group_id,
            installment_number=idx + 1,
            installment_total=total_occ,
            tags_json=tags_resolved,
            observations=(payload.observations or "").strip() or None,
        )
        db.add(entry)
        created_entries.append(entry)

    await db.flush()

    if normalized_allocs:
        for created_entry in created_entries:
            scaled = _scale_allocations_for_amount(normalized_allocs, float(created_entry.original_amount))
            for item in scaled:
                db.add(
                    FinancasEntryAllocation(
                        workspace_id=workspace_id,
                        entry_id=created_entry.id,
                        category_id=item["category_id"],
                        cost_center_id=item["cost_center_id"],
                        amount=item["amount"],
                        percentage=item["percentage"],
                        observations=item["observations"],
                    )
                )
        await db.flush()

    if payload.settle_now and created_entries:
        first_entry = created_entries[0]
        target_acc_id = payload.account_id
        if not target_acc_id:
            default_acc = await db.scalar(
                select(FinancasAccount)
                .where(
                    FinancasAccount.workspace_id == workspace_id,
                    FinancasAccount.status.is_(True),
                )
                .order_by(FinancasAccount.is_default.desc())
            )
            if default_acc:
                target_acc_id = default_acc.id
        if target_acc_id:
            s_date = (payload.settlement_date or due_date_str)[:10]
            first_entry.account_id = target_acc_id
            db.add(
                FinancasSettlement(
                    workspace_id=workspace_id,
                    entry_id=first_entry.id,
                    account_id=target_acc_id,
                    payment_method_id=payload.payment_method_id,
                    settlement_date=s_date,
                    principal_amount=first_entry.original_amount,
                    interest_amount=0.0,
                    discount_amount=0.0,
                    net_amount=first_entry.original_amount,
                    observations="Baixa automática no lançamento.",
                )
            )
            await db.flush()
            await _recalculate_entry_totals(db, workspace_id, first_entry)

    await db.commit()
    return {
        "status": "ok",
        "id": str(created_entries[0].id),
        "created_count": len(created_entries),
        "message": (
            f"Foram gerados {len(created_entries)} lançamentos com sucesso!"
            if len(created_entries) > 1
            else "Título cadastrado com sucesso!"
        ),
    }


def _is_direct_origin_entry(entry: FinancasEntry) -> bool:
    if (entry.code or "").startswith("AV-"):
        return True
    meta = entry.external_metadata_json
    return isinstance(meta, dict) and meta.get("origin") == "lancamentos_direct"


async def get_entry_detail(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
) -> FinancasEntryDetailResponse:
    """Retorna um Título enriquecido com suas baixas (settlements), rateios e dependências."""
    await ensure_financas_defaults(db, workspace_id)
    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Título não encontrado.")
    deps = await get_form_dependencies(db, workspace_id)
    rows = await _build_entry_rows(db, [entry], deps, date.today().isoformat())
    return FinancasEntryDetailResponse(entry=rows[0], deps=deps)


async def update_entry(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: FinancasEntryUpdate,
) -> dict[str, Any]:
    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Título não encontrado.")

    data = payload.model_dump(exclude_unset=True)
    allocations_provided = "allocations" in data
    data.pop("allocations", None)
    if "tag_ids" in data:
        tag_ids = data.pop("tag_ids") or []
        all_tags = list(
            (
                await db.scalars(
                    select(FinancasTag).where(FinancasTag.workspace_id == workspace_id)
                )
            ).all()
        )
        tag_lookup = {str(t.id): {"id": str(t.id), "name": t.name, "color": t.color} for t in all_tags}
        entry.tags_json = [tag_lookup[tid] for tid in tag_ids if tid in tag_lookup]

    if "party_id" in data and data["party_id"]:
        requested_party_id = data.pop("party_id")
        party = await _resolve_party_or_person(
            db,
            workspace_id,
            requested_party_id,
            provision_if_missing=True,
            entry_type=entry.entry_type,
        )
        if party:
            entry.party_id = party.id
            entry.party_name = party.trade_name or party.name
            entry.party_document = party.document

    if not allocations_provided and "category_id" in data and data["category_id"] is not None:
        await _assert_leaf_category(db, workspace_id, data["category_id"])

    raw_orig_amount = data.get("original_amount")
    if raw_orig_amount is not None:
        settled_principal = float(
            (
                await db.scalar(
                    select(func.coalesce(func.sum(FinancasSettlement.principal_amount), 0.0)).where(
                        FinancasSettlement.workspace_id == workspace_id,
                        FinancasSettlement.entry_id == entry.id,
                    )
                )
            )
            or 0.0
        )
        if round(float(raw_orig_amount), 2) < round(settled_principal, 2) - 0.05:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"O valor do título (R$ {float(raw_orig_amount):,.2f}) não pode ser menor que o "
                    f"total já amortizado nas baixas (R$ {settled_principal:,.2f})."
                ),
            )
    effective_amount = float(
        raw_orig_amount if raw_orig_amount is not None else (entry.original_amount or 0.0)
    )
    normalized_allocs: list[dict[str, Any]] = []
    if allocations_provided and payload.allocations:
        normalized_allocs, primary_cat_id, primary_cc_id = await _validate_and_normalize_allocations(
            db,
            workspace_id,
            effective_amount,
            payload.allocations,
        )
        data["category_id"] = primary_cat_id
        data["cost_center_id"] = primary_cc_id

    for k, v in data.items():
        setattr(entry, k, v)

    if allocations_provided:
        await db.execute(
            delete(FinancasEntryAllocation).where(
                FinancasEntryAllocation.workspace_id == workspace_id,
                FinancasEntryAllocation.entry_id == entry.id,
            )
        )
        for item in normalized_allocs:
            db.add(
                FinancasEntryAllocation(
                    workspace_id=workspace_id,
                    entry_id=entry.id,
                    category_id=item["category_id"],
                    cost_center_id=item["cost_center_id"],
                    amount=item["amount"],
                    percentage=item["percentage"],
                    observations=item["observations"],
                )
            )
    elif "original_amount" in data:
        existing_allocs = list(
            (
                await db.scalars(
                    select(FinancasEntryAllocation).where(
                        FinancasEntryAllocation.workspace_id == workspace_id,
                        FinancasEntryAllocation.entry_id == entry.id,
                    )
                )
            ).all()
        )
        if existing_allocs:
            scaled = _scale_allocations_for_amount(
                [
                    {
                        "category_id": row.category_id,
                        "cost_center_id": row.cost_center_id,
                        "amount": float(row.amount or 0.0),
                        "percentage": row.percentage,
                        "observations": row.observations,
                    }
                    for row in existing_allocs
                ],
                effective_amount,
            )
            for row, next_vals in zip(existing_allocs, scaled, strict=True):
                row.amount = next_vals["amount"]
                row.percentage = next_vals["percentage"]

    await db.flush()
    await _recalculate_entry_totals(db, workspace_id, entry)
    await db.commit()
    return {"status": "ok", "id": str(entry.id), "message": "Título atualizado com sucesso."}


async def delete_entry(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    delete_future_group: bool = False,
) -> dict[str, Any]:
    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Título não encontrado.")

    to_delete = [entry]
    if delete_future_group and entry.recurrence_group_id:
        futures = list(
            (
                await db.scalars(
                    select(FinancasEntry).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.recurrence_group_id == entry.recurrence_group_id,
                        FinancasEntry.due_date >= entry.due_date,
                        FinancasEntry.status == "pending",
                        FinancasEntry.id != entry.id,
                    )
                )
            ).all()
        )
        to_delete.extend(futures)

    count = len(to_delete)
    for item in to_delete:
        await db.delete(item)
    await db.commit()
    return {
        "deleted": True,
        "deleted_count": count,
        "message": (
            f"{count} lançamentos da recorrência excluídos com sucesso."
            if count > 1
            else "Lançamento excluído com sucesso."
        ),
    }


async def register_settlement(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: FinancasSettlementCreate,
) -> dict[str, Any]:
    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Título não encontrado para baixa.")

    acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == payload.account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    if not acc:
        raise HTTPException(status_code=400, detail="Selecione uma Conta / Carteira válida.")

    principal = round(float(payload.principal_amount), 2)
    interest = max(0.0, round(float(payload.interest_amount or 0.0), 2))
    discount = max(0.0, round(float(payload.discount_amount or 0.0), 2))
    fee = max(0.0, round(float(payload.fee_amount or 0.0), 2))
    current_balance = round(float(entry.balance_amount or 0.0), 2)

    if principal > (current_balance + 0.05):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"O valor amortizado (R$ {principal:,.2f}) não pode ser maior que o saldo em aberto "
                f"(R$ {current_balance:,.2f}). Use o campo Juros/Multa para acréscimos."
            ),
        )
    if abs(principal - current_balance) <= 0.05:
        principal = current_balance

    if entry.entry_type in ("receivable", "transfer_in"):
        net_amount = max(0.0, round(principal + interest - discount - fee, 2))
    else:
        net_amount = max(0.0, round(principal + interest + fee - discount, 2))
    s_date = (payload.settlement_date or date.today().isoformat())[:10]

    settlement = FinancasSettlement(
        workspace_id=workspace_id,
        entry_id=entry.id,
        account_id=acc.id,
        payment_method_id=payload.payment_method_id or entry.payment_method_id,
        settlement_date=s_date,
        principal_amount=principal,
        interest_amount=interest,
        discount_amount=discount,
        fee_amount=fee,
        net_amount=net_amount,
        document_ref=(payload.document_ref or "").strip() or None,
        observations=(payload.observations or "").strip() or None,
    )
    db.add(settlement)
    if not entry.account_id:
        entry.account_id = acc.id
    await db.flush()
    await _recalculate_entry_totals(db, workspace_id, entry)
    await db.commit()

    return {
        "status": "ok",
        "entry_status": entry.status,
        "balance_amount": entry.balance_amount,
        "paid_amount": entry.paid_amount,
        "message": (
            "Título quitado integralmente!"
            if entry.status == "paid"
            else f"Baixa parcial registrada! Saldo restante: R$ {entry.balance_amount:,.2f}"
        ),
    }


async def update_settlement(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    settlement_id: uuid.UUID,
    payload: FinancasSettlementUpdate,
) -> dict[str, Any]:
    """Edita uma baixa existente de um Título (conta, data, valores, documento e observações)."""
    settlement = await db.scalar(
        select(FinancasSettlement).where(
            FinancasSettlement.id == settlement_id,
            FinancasSettlement.workspace_id == workspace_id,
        )
    )
    if not settlement:
        raise HTTPException(status_code=404, detail="Lançamento de baixa não encontrado.")

    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == settlement.entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )
    if not entry:
        raise HTTPException(status_code=404, detail="Título vinculado não encontrado.")
    if entry.entry_type in ("transfer_out", "transfer_in"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transferências entre contas não podem ser editadas por este endpoint.",
        )
    if entry.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Não é possível editar lançamentos de um título cancelado.",
        )

    data = payload.model_dump(exclude_unset=True)
    if "account_id" in data and data["account_id"] is not None:
        acc = await db.scalar(
            select(FinancasAccount).where(
                FinancasAccount.id == data["account_id"],
                FinancasAccount.workspace_id == workspace_id,
            )
        )
        if not acc:
            raise HTTPException(status_code=400, detail="Selecione uma Conta / Carteira válida.")
        settlement.account_id = acc.id
    if "payment_method_id" in data:
        settlement.payment_method_id = data["payment_method_id"]
    if "settlement_date" in data and data["settlement_date"]:
        settlement.settlement_date = str(data["settlement_date"])[:10]
    if "document_ref" in data:
        settlement.document_ref = (data["document_ref"] or "").strip() or None
    if "observations" in data:
        settlement.observations = (data["observations"] or "").strip() or None

    new_principal = round(
        float(
            data["principal_amount"]
            if "principal_amount" in data and data["principal_amount"] is not None
            else (settlement.principal_amount or 0.0)
        ),
        2,
    )
    new_interest = max(
        0.0,
        round(
            float(
                data["interest_amount"]
                if "interest_amount" in data and data["interest_amount"] is not None
                else (settlement.interest_amount or 0.0)
            ),
            2,
        ),
    )
    new_discount = max(
        0.0,
        round(
            float(
                data["discount_amount"]
                if "discount_amount" in data and data["discount_amount"] is not None
                else (settlement.discount_amount or 0.0)
            ),
            2,
        ),
    )
    new_fee = max(
        0.0,
        round(
            float(
                data["fee_amount"]
                if "fee_amount" in data and data["fee_amount"] is not None
                else (settlement.fee_amount or 0.0)
            ),
            2,
        ),
    )

    other_principals = float(
        (
            await db.scalar(
                select(func.coalesce(func.sum(FinancasSettlement.principal_amount), 0.0)).where(
                    FinancasSettlement.workspace_id == workspace_id,
                    FinancasSettlement.entry_id == entry.id,
                    FinancasSettlement.id != settlement.id,
                )
            )
        )
        or 0.0
    )
    max_allowed = max(0.0, round(float(entry.original_amount or 0.0) - other_principals, 2))
    if new_principal > max_allowed + 0.05:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"O valor amortizado (R$ {new_principal:,.2f}) excede o saldo disponível do título "
                f"(R$ {max_allowed:,.2f}). Use o campo Juros/Multa para acréscimos."
            ),
        )
    if abs(new_principal - max_allowed) <= 0.05:
        new_principal = max_allowed

    if entry.entry_type in ("receivable", "transfer_in"):
        new_net = max(0.0, round(new_principal + new_interest - new_discount - new_fee, 2))
    else:
        new_net = max(0.0, round(new_principal + new_interest + new_fee - new_discount, 2))

    settlement.principal_amount = new_principal
    settlement.interest_amount = new_interest
    settlement.discount_amount = new_discount
    settlement.fee_amount = new_fee
    settlement.net_amount = new_net

    await db.flush()
    await _recalculate_entry_totals(db, workspace_id, entry)
    await db.commit()

    return {
        "status": "ok",
        "id": str(settlement.id),
        "entry_id": str(entry.id),
        "entry_status": entry.status,
        "balance_amount": entry.balance_amount,
        "paid_amount": entry.paid_amount,
        "net_amount": settlement.net_amount,
        "message": "Lançamento atualizado com sucesso.",
    }


async def delete_settlement(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    settlement_id: uuid.UUID,
) -> dict[str, Any]:
    settlement = await db.scalar(
        select(FinancasSettlement).where(
            FinancasSettlement.id == settlement_id,
            FinancasSettlement.workspace_id == workspace_id,
        )
    )
    if not settlement:
        raise HTTPException(status_code=404, detail="Registro de baixa não encontrado.")

    entry = await db.scalar(
        select(FinancasEntry).where(
            FinancasEntry.id == settlement.entry_id,
            FinancasEntry.workspace_id == workspace_id,
        )
    )

    if (
        entry
        and entry.entry_type in ("transfer_out", "transfer_in")
        and entry.recurrence_group_id
    ):
        pair_entries = list(
            (
                await db.scalars(
                    select(FinancasEntry).where(
                        FinancasEntry.workspace_id == workspace_id,
                        FinancasEntry.recurrence_group_id == entry.recurrence_group_id,
                        FinancasEntry.entry_type.in_(["transfer_out", "transfer_in"]),
                    )
                )
            ).all()
        )
        pair_ids = [pe.id for pe in pair_entries] or [entry.id]
        await db.execute(
            delete(FinancasSettlement).where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.entry_id.in_(pair_ids),
            )
        )
        await db.execute(
            delete(FinancasEntry).where(
                FinancasEntry.workspace_id == workspace_id,
                FinancasEntry.id.in_(pair_ids),
            )
        )
        await db.commit()
        return {
            "status": "ok",
            "message": "Transferência estornada com sucesso nas contas de origem e destino.",
        }

    await db.delete(settlement)
    await db.flush()
    if entry:
        if _is_direct_origin_entry(entry):
            remaining = await db.scalar(
                select(func.count(FinancasSettlement.id)).where(
                    FinancasSettlement.workspace_id == workspace_id,
                    FinancasSettlement.entry_id == entry.id,
                )
            )
            if (remaining or 0) == 0:
                await db.delete(entry)
                await db.commit()
                return {
                    "status": "ok",
                    "message": "Lançamento estornado com sucesso.",
                }
        await _recalculate_entry_totals(db, workspace_id, entry)
    await db.commit()
    return {
        "status": "ok",
        "message": "Baixa estornada com sucesso. O saldo do título foi recalculado.",
    }


# =============================================================================
# 7. EXTRATO DE MOVIMENTAÇÕES (/app/financas/extrato) & LANÇAMENTO AVULSO
# =============================================================================


async def create_direct_movement(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: FinancasDirectMovementRequest,
) -> dict[str, Any]:
    """Cria um título já liquidado (Entrada ou Saída Avulsa) diretamente pelo Extrato de Movimentações."""
    acc = await db.scalar(
        select(FinancasAccount).where(
            FinancasAccount.id == payload.account_id,
            FinancasAccount.workspace_id == workspace_id,
        )
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Conta selecionada não encontrada.")

    await ensure_financas_defaults(db, workspace_id)
    await _assert_leaf_category(db, workspace_id, payload.category_id)

    is_in = payload.direction == "in"
    entry_type = "receivable" if is_in else "payable"
    mov_date = (payload.movement_date or date.today().isoformat())[:10]
    amount = round(float(payload.amount), 2)

    resolved_party_id: uuid.UUID | None = None
    party_name: str | None = None
    party_doc = None
    if payload.party_id:
        party = await _resolve_party_or_person(
            db,
            workspace_id,
            payload.party_id,
            provision_if_missing=True,
            entry_type=entry_type,
        )
        if party:
            resolved_party_id = party.id
            party_name = party.trade_name or party.name
            party_doc = party.document

    prefix = "CR" if is_in else "CP"
    ym = mov_date[:7].replace("-", "")
    code = f"{prefix}-{ym}-{random.randint(1000, 9999)}"
    entry = FinancasEntry(
        workspace_id=workspace_id,
        code=code,
        entry_type=entry_type,
        description=payload.description.strip(),
        document_number=(payload.document_number or "").strip() or code,
        party_id=resolved_party_id,
        party_name=party_name,
        party_document=party_doc,
        category_id=payload.category_id,
        cost_center_id=payload.cost_center_id,
        account_id=acc.id,
        payment_method_id=payload.payment_method_id,
        competence_date=mov_date,
        due_date=mov_date,
        original_amount=amount,
        paid_amount=amount,
        balance_amount=0.0,
        status="paid",
        last_settlement_date=mov_date,
        recurrence_type="single",
        observations=(payload.observations or "").strip() or None,
        external_metadata_json={"origin": "lancamentos_direct"},
    )
    db.add(entry)
    await db.flush()

    db.add(
        FinancasSettlement(
            workspace_id=workspace_id,
            entry_id=entry.id,
            account_id=acc.id,
            payment_method_id=payload.payment_method_id,
            settlement_date=mov_date,
            principal_amount=amount,
            net_amount=amount,
            document_ref=(payload.document_number or "").strip() or code,
            observations=(payload.observations or "").strip() or None,
        )
    )
    await db.commit()
    return {
        "status": "ok",
        "entry_id": str(entry.id),
        "code": code,
        "message": (
            f"{'Receita' if is_in else 'Despesa'} registrada com título {code} quitado na conta."
        ),
    }


async def get_statement(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    period: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    account_id: uuid.UUID | None = None,
    direction: str = "all",
    category_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    q: str | None = None,
) -> FinancasStatementResponse:
    """Retorna o Extrato Bancário / Razão de Movimentações Efetivadas (settlements) com saldo acumulado."""
    await ensure_financas_defaults(db, workspace_id)
    resolved_period, date_from, date_to = _resolve_period_bounds(period, date_from, date_to)
    deps = await get_form_dependencies(db, workspace_id)

    # 1. Saldo Inicial Acumulado antes de date_from
    acc_stmt = select(FinancasAccount).where(
        FinancasAccount.workspace_id == workspace_id,
        FinancasAccount.status.is_(True),
    )
    if account_id:
        acc_stmt = acc_stmt.where(FinancasAccount.id == account_id)
    selected_accounts = list((await db.scalars(acc_stmt)).all())
    base_initial = sum(float(a.initial_balance or 0.0) for a in selected_accounts)

    prior_stmt = (
        select(
            FinancasEntry.entry_type,
            func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
        )
        .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
        .where(
            FinancasSettlement.workspace_id == workspace_id,
            FinancasSettlement.settlement_date < date_from,
            FinancasEntry.status != "cancelled",
        )
    )
    if account_id:
        prior_stmt = prior_stmt.where(FinancasSettlement.account_id == account_id)
    prior_stmt = prior_stmt.group_by(FinancasEntry.entry_type)
    prior_rows = (await db.execute(prior_stmt)).all()

    prior_in = sum(float(amt or 0) for etype, amt in prior_rows if etype in ("receivable", "transfer_in"))
    prior_out = sum(float(amt or 0) for etype, amt in prior_rows if etype in ("payable", "transfer_out"))
    opening_balance = round(base_initial + prior_in - prior_out, 2)

    # 2. Movimentações Efetivadas no período
    mov_stmt = (
        select(FinancasSettlement, FinancasEntry)
        .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
        .where(
            FinancasSettlement.workspace_id == workspace_id,
            FinancasSettlement.settlement_date >= date_from,
            FinancasSettlement.settlement_date <= date_to,
            FinancasEntry.status != "cancelled",
        )
    )
    if account_id:
        mov_stmt = mov_stmt.where(FinancasSettlement.account_id == account_id)
    if category_id:
        cat_ids = await _get_category_descendant_ids(db, workspace_id, category_id)
        mov_stmt = mov_stmt.where(_category_filter_clause(workspace_id, cat_ids))
    if cost_center_id:
        mov_stmt = mov_stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
    if direction == "in":
        mov_stmt = mov_stmt.where(FinancasEntry.entry_type.in_(["receivable", "transfer_in"]))
    elif direction == "out":
        mov_stmt = mov_stmt.where(FinancasEntry.entry_type.in_(["payable", "transfer_out"]))
    if q and q.strip():
        like = f"%{q.strip()}%"
        mov_stmt = mov_stmt.where(
            or_(
                FinancasEntry.description.ilike(like),
                FinancasEntry.code.ilike(like),
                FinancasEntry.party_name.ilike(like),
                FinancasSettlement.document_ref.ilike(like),
            )
        )
    mov_stmt = mov_stmt.order_by(
        FinancasSettlement.settlement_date.asc(),
        FinancasSettlement.created_at.asc(),
    )
    pairs = (await db.execute(mov_stmt)).all()

    cat_map = {uuid.UUID(c["id"]): c for c in deps["categories"]}
    cc_map = {uuid.UUID(cc["id"]): cc for cc in deps["cost_centers"]}
    acc_map = {uuid.UUID(a["id"]): a for a in deps["accounts"]}
    pm_map = {uuid.UUID(pm["id"]): pm for pm in deps["payment_methods"]}

    stmt_entry_ids = list({e.id for _, e in pairs})
    allocations_by_entry = await _load_allocations_by_entry(db, stmt_entry_ids, cat_map, cc_map)

    running_balance = opening_balance
    total_in = 0.0
    total_out = 0.0
    rows: list[dict[str, Any]] = []

    for s, e in pairs:
        is_in = e.entry_type in ("receivable", "transfer_in")
        amt = round(float(s.net_amount or 0.0), 2)
        if is_in:
            running_balance = round(running_balance + amt, 2)
            total_in = round(total_in + amt, 2)
        else:
            running_balance = round(running_balance - amt, 2)
            total_out = round(total_out + amt, 2)

        acc_info = acc_map.get(s.account_id)
        cat_info = cat_map.get(e.category_id) if e.category_id else None
        cc_info = cc_map.get(e.cost_center_id) if e.cost_center_id else None
        pm_info = pm_map.get(s.payment_method_id) if s.payment_method_id else None

        rows.append(
            {
                "settlement_id": str(s.id),
                "entry_id": str(e.id),
                "code": e.code,
                "entry_type": e.entry_type,
                "direction": "in" if is_in else "out",
                "movement_date": s.settlement_date,
                "due_date": e.due_date,
                "description": e.description,
                "document_ref": s.document_ref or e.document_number,
                "party_name": e.party_name or ("Transferência Interna" if "transfer" in e.entry_type else "Caixa"),
                "category_name": f"{cat_info['code']} - {cat_info['name']}" if cat_info else "--",
                "cost_center_name": f"{cc_info['code']} - {cc_info['name']}" if cc_info else "--",
                "account_id": str(s.account_id),
                "account_name": acc_info["name"] if acc_info else "Conta Financeira",
                "account_color": acc_info["color"] if acc_info else "#06064D",
                "payment_method_name": pm_info["name"] if pm_info else "--",
                "principal_amount": round(float(s.principal_amount or 0), 2),
                "interest_amount": round(float(s.interest_amount or 0), 2),
                "discount_amount": round(float(s.discount_amount or 0), 2),
                "fee_amount": round(float(s.fee_amount or 0), 2),
                "amount": amt,
                "running_balance": running_balance,
                "observations": s.observations,
                "allocations": allocations_by_entry.get(e.id, []),
                "allocations_count": len(allocations_by_entry.get(e.id, [])),
            }
        )

    return FinancasStatementResponse(
        rows=rows,
        metrics={
            "opening_balance": opening_balance,
            "total_inflows": total_in,
            "total_outflows": total_out,
            "net_result": round(total_in - total_out, 2),
            "closing_balance": round(opening_balance + total_in - total_out, 2),
            "movements_count": len(rows),
        },
        filters={
            "period": resolved_period,
            "date_from": date_from,
            "date_to": date_to,
            "account_id": str(account_id) if account_id else None,
            "direction": direction,
            "category_id": str(category_id) if category_id else None,
            "cost_center_id": str(cost_center_id) if cost_center_id else None,
            "q": q or "",
        },
        deps=deps,
    )


async def list_settlements(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    tab: str = "all",
    period: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    settlement_kind: str = "all",
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    party_id: uuid.UUID | None = None,
    payment_method_id: uuid.UUID | None = None,
    q: str | None = None,
) -> FinancasSettlementsListResponse:
    """Lista Lançamentos efetivados nas Contas (baixas totais/parciais, avulsos e transferências)."""
    await ensure_financas_defaults(db, workspace_id)
    resolved_period, date_from, date_to = _resolve_period_bounds(period, date_from, date_to)
    deps = await get_form_dependencies(db, workspace_id)

    norm_tab = (tab or "all").strip().lower()
    if norm_tab not in ("all", "receivable", "payable", "transfers"):
        norm_tab = "all"
    norm_kind = (settlement_kind or "all").strip().lower()
    if norm_kind not in ("all", "full", "partial", "direct"):
        norm_kind = "all"

    stmt = (
        select(FinancasSettlement, FinancasEntry)
        .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
        .where(
            FinancasSettlement.workspace_id == workspace_id,
            FinancasSettlement.settlement_date >= date_from,
            FinancasSettlement.settlement_date <= date_to,
            FinancasEntry.status != "cancelled",
        )
    )
    if norm_tab == "receivable":
        stmt = stmt.where(FinancasEntry.entry_type == "receivable")
    elif norm_tab == "payable":
        stmt = stmt.where(FinancasEntry.entry_type == "payable")
    elif norm_tab == "transfers":
        stmt = stmt.where(FinancasEntry.entry_type.in_(["transfer_out", "transfer_in"]))

    if account_id:
        stmt = stmt.where(FinancasSettlement.account_id == account_id)
    if category_id:
        cat_ids = await _get_category_descendant_ids(db, workspace_id, category_id)
        stmt = stmt.where(_category_filter_clause(workspace_id, cat_ids))
    if cost_center_id:
        stmt = stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
    if party_id:
        resolved_party = await _resolve_party_or_person(
            db,
            workspace_id,
            party_id,
            provision_if_missing=False,
        )
        if resolved_party:
            stmt = stmt.where(FinancasEntry.party_id == resolved_party.id)
        else:
            stmt = stmt.where(FinancasEntry.id.is_(None))
    if payment_method_id:
        stmt = stmt.where(FinancasSettlement.payment_method_id == payment_method_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                FinancasEntry.description.ilike(like),
                FinancasEntry.code.ilike(like),
                FinancasEntry.party_name.ilike(like),
                FinancasEntry.document_number.ilike(like),
                FinancasSettlement.document_ref.ilike(like),
                FinancasSettlement.observations.ilike(like),
            )
        )

    stmt = stmt.order_by(
        FinancasSettlement.settlement_date.desc(),
        FinancasSettlement.created_at.desc(),
    )
    pairs = (await db.execute(stmt)).all()

    cat_map = {uuid.UUID(c["id"]): c for c in deps["categories"]}
    cc_map = {uuid.UUID(cc["id"]): cc for cc in deps["cost_centers"]}
    acc_map = {uuid.UUID(a["id"]): a for a in deps["accounts"]}
    pm_map = {uuid.UUID(pm["id"]): pm for pm in deps["payment_methods"]}

    entry_ids = list({e.id for _, e in pairs})
    settlement_order_by_entry: dict[uuid.UUID, list[uuid.UUID]] = {}
    if entry_ids:
        all_entry_settlements = (
            await db.execute(
                select(FinancasSettlement.id, FinancasSettlement.entry_id)
                .where(
                    FinancasSettlement.workspace_id == workspace_id,
                    FinancasSettlement.entry_id.in_(entry_ids),
                )
                .order_by(
                    FinancasSettlement.settlement_date.asc(),
                    FinancasSettlement.created_at.asc(),
                )
            )
        ).all()
        for sid, eid in all_entry_settlements:
            settlement_order_by_entry.setdefault(eid, []).append(sid)

    allocations_by_entry = await _load_allocations_by_entry(db, entry_ids, cat_map, cc_map)

    transfer_groups = {
        e.recurrence_group_id
        for _, e in pairs
        if e.entry_type in ("transfer_out", "transfer_in") and e.recurrence_group_id
    }
    transfer_counterparts: dict[str, dict[str, uuid.UUID | None]] = {}
    if transfer_groups:
        trf_entries = (
            await db.execute(
                select(
                    FinancasEntry.recurrence_group_id,
                    FinancasEntry.entry_type,
                    FinancasEntry.account_id,
                ).where(
                    FinancasEntry.workspace_id == workspace_id,
                    FinancasEntry.recurrence_group_id.in_(list(transfer_groups)),
                    FinancasEntry.entry_type.in_(["transfer_out", "transfer_in"]),
                )
            )
        ).all()
        for grp, etype, acc_id in trf_entries:
            if grp:
                transfer_counterparts.setdefault(grp, {})[etype] = acc_id

    transfer_out_groups_in_pairs = {
        e.recurrence_group_id
        for _, e in pairs
        if e.entry_type == "transfer_out" and e.recurrence_group_id
    }

    rows: list[dict[str, Any]] = []
    include_transfers_in_balance = account_id is not None
    total_in = 0.0
    total_out = 0.0
    total_transfers = 0.0
    full_count = 0
    partial_count = 0
    direct_count = 0
    transfer_count = 0

    for s, e in pairs:
        is_transfer = e.entry_type in ("transfer_out", "transfer_in")
        if (
            account_id is None
            and e.entry_type == "transfer_in"
            and e.recurrence_group_id in transfer_out_groups_in_pairs
        ):
            continue

        order_list = settlement_order_by_entry.get(e.id, [])
        total_for_entry = len(order_list)
        seq_idx = order_list.index(s.id) + 1 if s.id in order_list else 1

        is_direct_origin = _is_direct_origin_entry(e)
        if is_transfer:
            s_kind = "transfer"
            s_kind_label = "Transferência"
            s_seq = None
        elif (
            e.status == "partial"
            or total_for_entry > 1
            or round(float(s.principal_amount or 0.0), 2) + 0.01
            < round(float(e.original_amount or 0.0), 2)
        ):
            s_kind = "partial"
            s_kind_label = "Parcial"
            s_seq = f"{seq_idx}/{total_for_entry}" if total_for_entry > 1 else None
        else:
            s_kind = "full"
            s_kind_label = "Total"
            s_seq = None

        if norm_kind == "direct":
            if is_transfer or not is_direct_origin:
                continue
        elif norm_kind != "all" and s_kind != norm_kind:
            continue

        is_in = e.entry_type in ("receivable", "transfer_in")
        amt = round(float(s.net_amount or 0.0), 2)
        if is_transfer and not include_transfers_in_balance:
            total_transfers = round(total_transfers + amt, 2)
        else:
            if is_in:
                total_in = round(total_in + amt, 2)
            else:
                total_out = round(total_out + amt, 2)

        if s_kind == "full":
            full_count += 1
        elif s_kind == "partial":
            partial_count += 1
        elif s_kind == "transfer":
            transfer_count += 1
        if not is_transfer and is_direct_origin:
            direct_count += 1

        acc_info = acc_map.get(s.account_id)
        counterpart_id: uuid.UUID | None = None
        if is_transfer and e.recurrence_group_id:
            other_type = "transfer_in" if e.entry_type == "transfer_out" else "transfer_out"
            counterpart_id = transfer_counterparts.get(e.recurrence_group_id, {}).get(other_type)
        counterpart_info = acc_map.get(counterpart_id) if counterpart_id else None
        cat_info = cat_map.get(e.category_id) if e.category_id else None
        cc_info = cc_map.get(e.cost_center_id) if e.cost_center_id else None
        pm_info = pm_map.get(s.payment_method_id) if s.payment_method_id else None

        rows.append(
            {
                "settlement_id": str(s.id),
                "entry_id": str(e.id),
                "code": e.code,
                "entry_type": e.entry_type,
                "direction": "in" if is_in else "out",
                "settlement_kind": s_kind,
                "settlement_kind_label": s_kind_label,
                "settlement_sequence": s_seq,
                "movement_date": s.settlement_date,
                "due_date": e.due_date,
                "competence_date": e.competence_date,
                "description": e.description,
                "document_ref": s.document_ref or e.document_number,
                "document_number": e.document_number,
                "party_id": str(e.party_id) if e.party_id else None,
                "party_name": e.party_name,
                "account_id": str(s.account_id),
                "account_name": acc_info["name"] if acc_info else "Conta Financeira",
                "counterpart_account_id": str(counterpart_id) if counterpart_id else None,
                "counterpart_account_name": (
                    counterpart_info["name"] if counterpart_info else None
                ),
                "category_id": str(e.category_id) if e.category_id else None,
                "category_name": (
                    f"{cat_info['code']} - {cat_info['name']}" if cat_info else None
                ),
                "cost_center_id": str(e.cost_center_id) if e.cost_center_id else None,
                "cost_center_name": (
                    f"{cc_info['code']} - {cc_info['name']}" if cc_info else None
                ),
                "payment_method_id": str(s.payment_method_id) if s.payment_method_id else None,
                "payment_method_name": pm_info["name"] if pm_info else None,
                "principal_amount": round(float(s.principal_amount or 0.0), 2),
                "interest_amount": round(float(s.interest_amount or 0.0), 2),
                "discount_amount": round(float(s.discount_amount or 0.0), 2),
                "fee_amount": round(float(s.fee_amount or 0.0), 2),
                "amount": amt,
                "entry_original_amount": round(float(e.original_amount or 0.0), 2),
                "entry_paid_amount": round(float(e.paid_amount or 0.0), 2),
                "entry_balance_amount": round(float(e.balance_amount or 0.0), 2),
                "entry_status": e.status,
                "observations": s.observations,
                "entry_observations": e.observations,
                "allocations_count": len(allocations_by_entry.get(e.id, [])),
            }
        )

    running = 0.0
    for row in reversed(rows):
        if norm_tab == "transfers" and not include_transfers_in_balance:
            row["running_balance"] = None
        elif row["settlement_kind"] == "transfer" and not include_transfers_in_balance:
            row["running_balance"] = 0.0 if running == 0 else round(running, 2)
        else:
            if row["direction"] == "in":
                running = round(running + float(row["amount"]), 2)
            else:
                running = round(running - float(row["amount"]), 2)
            if running == 0:
                running = 0.0
            row["running_balance"] = running

    net_result = round(total_in - total_out, 2)
    if net_result == 0:
        net_result = 0.0

    return FinancasSettlementsListResponse(
        rows=rows,
        metrics={
            "total_count": len(rows),
            "total_inflows": total_in,
            "total_outflows": total_out,
            "net_result": net_result,
            "total_transfers": round(total_transfers, 2),
            "transfers_included_in_balance": include_transfers_in_balance,
            "full_count": full_count,
            "partial_count": partial_count,
            "direct_count": direct_count,
            "transfer_count": transfer_count,
        },
        filters={
            "tab": norm_tab,
            "period": resolved_period,
            "date_from": date_from,
            "date_to": date_to,
            "settlement_kind": norm_kind,
            "account_id": str(account_id) if account_id else None,
            "category_id": str(category_id) if category_id else None,
            "cost_center_id": str(cost_center_id) if cost_center_id else None,
            "party_id": str(party_id) if party_id else None,
            "payment_method_id": str(payment_method_id) if payment_method_id else None,
            "q": q or "",
        },
        deps=deps,
    )


# =============================================================================
# 8. FLUXO DE CAIXA (/app/financas/fluxo-de-caixa) — CONSOLIDADO, REALIZADO E PREVISTO
# =============================================================================


async def get_cash_flow(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    period: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    regime: str = "all",
    situation: str = "all",
    direction: str = "all",
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
    q: str | None = None,
) -> FinancasCashFlowResponse:
    await ensure_financas_defaults(db, workspace_id)
    resolved_period, date_from, date_to = _resolve_period_bounds(period, date_from, date_to)
    today_iso = date.today().isoformat()
    deps = await get_form_dependencies(db, workspace_id)

    acc_stmt = select(FinancasAccount).where(
        FinancasAccount.workspace_id == workspace_id,
        FinancasAccount.status.is_(True),
    )
    if account_id:
        acc_stmt = acc_stmt.where(FinancasAccount.id == account_id)
    selected_accounts = list((await db.scalars(acc_stmt)).all())
    base_initial = sum(float(a.initial_balance or 0.0) for a in selected_accounts)

    prior_stmt = (
        select(
            FinancasEntry.entry_type,
            func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
        )
        .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
        .where(
            FinancasSettlement.workspace_id == workspace_id,
            FinancasSettlement.settlement_date < date_from,
            FinancasEntry.status != "cancelled",
        )
    )
    if account_id:
        prior_stmt = prior_stmt.where(FinancasSettlement.account_id == account_id)
    prior_stmt = prior_stmt.group_by(FinancasEntry.entry_type)
    prior_rows = (await db.execute(prior_stmt)).all()
    prior_in = sum(float(amt or 0) for etype, amt in prior_rows if etype in ("receivable", "transfer_in"))
    prior_out = sum(float(amt or 0) for etype, amt in prior_rows if etype in ("payable", "transfer_out"))
    opening_balance = round(base_initial + prior_in - prior_out, 2)

    cat_map = {uuid.UUID(c["id"]): c for c in deps["categories"]}
    cc_map = {uuid.UUID(cc["id"]): cc for cc in deps["cost_centers"]}
    acc_map = {uuid.UUID(a["id"]): a for a in deps["accounts"]}
    pm_map = {uuid.UUID(pm["id"]): pm for pm in deps["payment_methods"]}

    movements: list[dict[str, Any]] = []
    cf_cat_ids_set: set[str] | None = None
    if category_id:
        cf_cat_ids = await _get_category_descendant_ids(db, workspace_id, category_id)
        cf_cat_ids_set = {str(cid) for cid in cf_cat_ids}

    # 1. Realizados
    if regime in ("all", "realized") and situation in ("all", "realized"):
        r_stmt = (
            select(FinancasSettlement, FinancasEntry)
            .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
            .where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.settlement_date >= date_from,
                FinancasSettlement.settlement_date <= date_to,
                FinancasEntry.status != "cancelled",
            )
        )
        if account_id:
            r_stmt = r_stmt.where(FinancasSettlement.account_id == account_id)
        if category_id:
            r_stmt = r_stmt.where(_category_filter_clause(workspace_id, cf_cat_ids))
        if cost_center_id:
            r_stmt = r_stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
        if direction == "in":
            r_stmt = r_stmt.where(FinancasEntry.entry_type.in_(["receivable", "transfer_in"]))
        elif direction == "out":
            r_stmt = r_stmt.where(FinancasEntry.entry_type.in_(["payable", "transfer_out"]))
        if q and q.strip():
            like = f"%{q.strip()}%"
            r_stmt = r_stmt.where(
                or_(
                    FinancasEntry.description.ilike(like),
                    FinancasEntry.code.ilike(like),
                    FinancasEntry.party_name.ilike(like),
                )
            )
        r_pairs = (await db.execute(r_stmt)).all()
        r_allocs_by_entry = await _load_allocations_by_entry(
            db, list({e.id for _, e in r_pairs}), cat_map, cc_map
        )
        for s, e in r_pairs:
            is_in = e.entry_type in ("receivable", "transfer_in")
            e_allocs = r_allocs_by_entry.get(e.id, [])
            base_amt = round(float(s.net_amount or 0), 2)
            if e_allocs and (cf_cat_ids_set is not None or cost_center_id is not None):
                matching_sum = sum(
                    float(a["amount"] or 0.0)
                    for a in e_allocs
                    if (cf_cat_ids_set is None or a["category_id"] in cf_cat_ids_set)
                    and (cost_center_id is None or a["cost_center_id"] == str(cost_center_id))
                )
                orig_total = float(e.original_amount or 0.0)
                mov_amt = round(base_amt * (matching_sum / orig_total), 2) if orig_total > 0 else 0.0
                if mov_amt <= 0:
                    continue
            else:
                mov_amt = base_amt

            acc_info = acc_map.get(s.account_id)
            cat_info = cat_map.get(e.category_id) if e.category_id else None
            cc_info = cc_map.get(e.cost_center_id) if e.cost_center_id else None
            pm_info = pm_map.get(s.payment_method_id) if s.payment_method_id else None
            movements.append(
                {
                    "uid": f"R-{s.id}",
                    "settlement_id": str(s.id),
                    "entry_id": str(e.id),
                    "code": e.code,
                    "entry_type": e.entry_type,
                    "direction": "in" if is_in else "out",
                    "regime": "realized",
                    "status_label": "Realizado",
                    "movement_date": s.settlement_date,
                    "due_date": e.due_date,
                    "description": e.description,
                    "document_number": e.document_number,
                    "party_name": e.party_name or "Transferência / Caixa",
                    "category_name": f"{cat_info['code']} - {cat_info['name']}" if cat_info else "--",
                    "cost_center_name": f"{cc_info['code']} - {cc_info['name']}" if cc_info else "--",
                    "account_id": str(s.account_id),
                    "account_name": acc_info["name"] if acc_info else "Conta Financeira",
                    "payment_method_name": pm_info["name"] if pm_info else "--",
                    "amount": mov_amt,
                    "allocations": e_allocs,
                    "allocations_count": len(e_allocs),
                }
            )

    # 2. Previstos (Saldos em aberto de títulos pendentes/parciais)
    if regime in ("all", "projected") and situation in ("all", "overdue", "due_today", "upcoming", "open"):
        p_stmt = select(FinancasEntry).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.due_date >= date_from,
            FinancasEntry.due_date <= date_to,
            FinancasEntry.status.in_(["pending", "partial"]),
            FinancasEntry.balance_amount > 0,
        )
        if account_id:
            p_stmt = p_stmt.where(FinancasEntry.account_id == account_id)
        if category_id:
            p_stmt = p_stmt.where(_category_filter_clause(workspace_id, cf_cat_ids))
        if cost_center_id:
            p_stmt = p_stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
        if direction == "in":
            p_stmt = p_stmt.where(FinancasEntry.entry_type == "receivable")
        elif direction == "out":
            p_stmt = p_stmt.where(FinancasEntry.entry_type == "payable")
        if situation == "overdue":
            p_stmt = p_stmt.where(FinancasEntry.due_date < today_iso)
        elif situation == "due_today":
            p_stmt = p_stmt.where(FinancasEntry.due_date == today_iso)
        elif situation == "upcoming":
            p_stmt = p_stmt.where(FinancasEntry.due_date > today_iso)
        if q and q.strip():
            like = f"%{q.strip()}%"
            p_stmt = p_stmt.where(
                or_(
                    FinancasEntry.description.ilike(like),
                    FinancasEntry.code.ilike(like),
                    FinancasEntry.party_name.ilike(like),
                )
            )
        p_entries = list((await db.scalars(p_stmt)).all())
        p_allocs_by_entry = await _load_allocations_by_entry(
            db, [e.id for e in p_entries], cat_map, cc_map
        )
        for e in p_entries:
            is_in = e.entry_type == "receivable"
            e_allocs = p_allocs_by_entry.get(e.id, [])
            base_amt = round(float(e.balance_amount or 0), 2)
            if e_allocs and (cf_cat_ids_set is not None or cost_center_id is not None):
                matching_sum = sum(
                    float(a["amount"] or 0.0)
                    for a in e_allocs
                    if (cf_cat_ids_set is None or a["category_id"] in cf_cat_ids_set)
                    and (cost_center_id is None or a["cost_center_id"] == str(cost_center_id))
                )
                orig_total = float(e.original_amount or 0.0)
                mov_amt = round(base_amt * (matching_sum / orig_total), 2) if orig_total > 0 else 0.0
                if mov_amt <= 0:
                    continue
            else:
                mov_amt = base_amt

            acc_info = acc_map.get(e.account_id) if e.account_id else None
            cat_info = cat_map.get(e.category_id) if e.category_id else None
            cc_info = cc_map.get(e.cost_center_id) if e.cost_center_id else None
            pm_info = pm_map.get(e.payment_method_id) if e.payment_method_id else None
            movements.append(
                {
                    "uid": f"P-{e.id}",
                    "settlement_id": None,
                    "entry_id": str(e.id),
                    "code": e.code,
                    "entry_type": e.entry_type,
                    "direction": "in" if is_in else "out",
                    "regime": "projected",
                    "status_label": (
                        "Previsto (Vencido)"
                        if e.due_date < today_iso
                        else ("Previsto (Saldo Parcial)" if e.status == "partial" else "Previsto (Em Aberto)")
                    ),
                    "movement_date": e.due_date,
                    "due_date": e.due_date,
                    "description": e.description,
                    "document_number": e.document_number,
                    "party_name": e.party_name or "Não vinculado",
                    "category_name": f"{cat_info['code']} - {cat_info['name']}" if cat_info else "--",
                    "cost_center_name": f"{cc_info['code']} - {cc_info['name']}" if cc_info else "--",
                    "account_id": str(e.account_id) if e.account_id else None,
                    "account_name": acc_info["name"] if acc_info else "A definir na baixa",
                    "payment_method_name": pm_info["name"] if pm_info else "--",
                    "amount": mov_amt,
                    "allocations": e_allocs,
                    "allocations_count": len(e_allocs),
                }
            )

    movements.sort(
        key=lambda m: (
            m["movement_date"],
            0 if m["regime"] == "realized" else 1,
            m["code"],
        )
    )

    running_balance = opening_balance
    realized_in = 0.0
    realized_out = 0.0
    projected_in = 0.0
    projected_out = 0.0
    daily_map: dict[str, dict[str, Any]] = {}

    for mov in movements:
        amt = mov["amount"]
        if mov["direction"] == "in":
            running_balance = round(running_balance + amt, 2)
            if mov["regime"] == "realized":
                realized_in += amt
            else:
                projected_in += amt
        else:
            running_balance = round(running_balance - amt, 2)
            if mov["regime"] == "realized":
                realized_out += amt
            else:
                projected_out += amt
        mov["running_balance"] = running_balance

        d = mov["movement_date"]
        if d not in daily_map:
            daily_map[d] = {
                "date": d,
                "inflows": 0.0,
                "outflows": 0.0,
                "net": 0.0,
                "closing_balance": running_balance,
            }
        if mov["direction"] == "in":
            daily_map[d]["inflows"] = round(daily_map[d]["inflows"] + amt, 2)
        else:
            daily_map[d]["outflows"] = round(daily_map[d]["outflows"] + amt, 2)
        daily_map[d]["net"] = round(daily_map[d]["inflows"] - daily_map[d]["outflows"], 2)
        daily_map[d]["closing_balance"] = running_balance

    total_in = round(realized_in + projected_in, 2)
    total_out = round(realized_out + projected_out, 2)

    return FinancasCashFlowResponse(
        rows=movements,
        daily_summary=list(daily_map.values()),
        metrics={
            "opening_balance": opening_balance,
            "realized_inflows": round(realized_in, 2),
            "realized_outflows": round(realized_out, 2),
            "projected_inflows": round(projected_in, 2),
            "projected_outflows": round(projected_out, 2),
            "total_inflows": total_in,
            "total_outflows": total_out,
            "net_result": round(total_in - total_out, 2),
            "realized_net_result": round(realized_in - realized_out, 2),
            "closing_realized_balance": round(opening_balance + realized_in - realized_out, 2),
            "closing_projected_balance": round(opening_balance + total_in - total_out, 2),
            "movements_count": len(movements),
        },
        filters={
            "period": resolved_period,
            "date_from": date_from,
            "date_to": date_to,
            "regime": regime,
            "situation": situation,
            "direction": direction,
            "account_id": str(account_id) if account_id else None,
            "category_id": str(category_id) if category_id else None,
            "cost_center_id": str(cost_center_id) if cost_center_id else None,
            "q": q or "",
        },
        deps=deps,
    )


async def list_upcoming_due_entries(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    days_ahead: int = 7,
    include_overdue: bool = True,
    entry_type: str = "all",
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    cost_center_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Lista títulos em aberto com vencimento próximo (e opcionalmente atrasados) ordenados por vencimento."""
    await ensure_financas_defaults(db, workspace_id)
    clamped_days = max(1, min(365, int(days_ahead)))
    today = date.today()
    today_iso = today.isoformat()
    limit_iso = (today + timedelta(days=clamped_days)).isoformat()

    allowed_types: tuple[str, ...] = ("payable", "receivable")
    if entry_type in ("payable", "receivable"):
        allowed_types = (entry_type,)

    stmt = select(FinancasEntry).where(
        FinancasEntry.workspace_id == workspace_id,
        FinancasEntry.entry_type.in_(allowed_types),
        FinancasEntry.status.in_(["pending", "partial"]),
        FinancasEntry.due_date <= limit_iso,
    )
    if not include_overdue:
        stmt = stmt.where(FinancasEntry.due_date >= today_iso)
    if account_id:
        stmt = stmt.where(FinancasEntry.account_id == account_id)
    if category_id:
        cat_ids = await _get_category_descendant_ids(db, workspace_id, category_id)
        stmt = stmt.where(_category_filter_clause(workspace_id, cat_ids))
    if cost_center_id:
        stmt = stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))

    stmt = stmt.order_by(FinancasEntry.due_date.asc(), FinancasEntry.created_at.desc())
    entries = list((await db.scalars(stmt)).all())

    deps = await get_form_dependencies(db, workspace_id)
    rows = await _build_entry_rows(db, entries, deps, today_iso)

    payable_total = 0.0
    receivable_total = 0.0
    overdue_count = 0
    overdue_amount = 0.0
    due_today_count = 0
    due_today_amount = 0.0
    upcoming_count = 0
    upcoming_amount = 0.0

    for row in rows:
        due_str = str(row.get("due_date") or today_iso)[:10]
        try:
            days_until = (date.fromisoformat(due_str) - today).days
        except ValueError:
            days_until = 0
        row["days_until_due"] = days_until
        row["is_overdue"] = bool(days_until < 0)

        bal = float(row.get("balance_amount") or 0.0)
        if row.get("entry_type") == "payable":
            payable_total += bal
        else:
            receivable_total += bal

        if days_until < 0:
            overdue_count += 1
            overdue_amount += bal
        elif days_until == 0:
            due_today_count += 1
            due_today_amount += bal
        else:
            upcoming_count += 1
            upcoming_amount += bal

    return {
        "rows": rows,
        "summary": {
            "days_ahead": clamped_days,
            "include_overdue": include_overdue,
            "reference_date": today_iso,
            "cutoff_date": limit_iso,
            "total_count": len(rows),
            "payable_total": round(payable_total, 2),
            "receivable_total": round(receivable_total, 2),
            "net_total": round(receivable_total - payable_total, 2),
            "overdue_count": overdue_count,
            "overdue_amount": round(overdue_amount, 2),
            "due_today_count": due_today_count,
            "due_today_amount": round(due_today_amount, 2),
            "upcoming_count": upcoming_count,
            "upcoming_amount": round(upcoming_amount, 2),
        },
        "filters": {
            "days_ahead": clamped_days,
            "include_overdue": include_overdue,
            "entry_type": entry_type,
            "account_id": str(account_id) if account_id else None,
            "category_id": str(category_id) if category_id else None,
            "cost_center_id": str(cost_center_id) if cost_center_id else None,
        },
    }


async def get_dre_summary(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    period: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    regime: str = "competence",
    cost_center_id: uuid.UUID | None = None,
    include_subcategories: bool = True,
) -> dict[str, Any]:
    """Calcula a DRE Gerencial resumida (Receitas vs Despesas) por competência ou caixa."""
    await ensure_financas_defaults(db, workspace_id)
    resolved_period, bound_from, bound_to = _resolve_period_bounds(period, date_from, date_to)
    norm_regime = "cash" if str(regime).strip().lower() == "cash" else "competence"

    all_cats = list(
        (
            await db.scalars(
                select(FinancasCategory).where(FinancasCategory.workspace_id == workspace_id)
            )
        ).all()
    )
    by_id, children_map, level_map, full_path_map = _build_category_tree_context(all_cats)

    cat_totals: dict[uuid.UUID, float] = {}
    cat_counts: dict[uuid.UUID, int] = {}
    unclassified_revenues = 0.0
    unclassified_expenses = 0.0
    total_revenues = 0.0
    total_expenses = 0.0
    processed_records = 0

    def _accumulate_bucket(
        cat_id: uuid.UUID | None,
        entry_type: str,
        amount: float,
    ) -> None:
        nonlocal total_revenues, total_expenses, unclassified_revenues, unclassified_expenses
        if amount <= 0:
            return
        is_revenue = entry_type == "receivable"
        if is_revenue:
            total_revenues += amount
        else:
            total_expenses += amount

        if cat_id and cat_id in by_id:
            cat_totals[cat_id] = round(cat_totals.get(cat_id, 0.0) + amount, 2)
            cat_counts[cat_id] = cat_counts.get(cat_id, 0) + 1
        elif is_revenue:
            unclassified_revenues += amount
        else:
            unclassified_expenses += amount

    if norm_regime == "cash":
        stmt = (
            select(FinancasSettlement, FinancasEntry)
            .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
            .where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.settlement_date >= bound_from,
                FinancasSettlement.settlement_date <= bound_to,
                FinancasEntry.status != "cancelled",
                FinancasEntry.entry_type.in_(["payable", "receivable"]),
            )
        )
        if cost_center_id:
            stmt = stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
        pairs = (await db.execute(stmt)).all()
        entry_ids = list({e.id for _, e in pairs})
        alloc_rows = (
            list(
                (
                    await db.scalars(
                        select(FinancasEntryAllocation).where(
                            FinancasEntryAllocation.entry_id.in_(entry_ids)
                        )
                    )
                ).all()
            )
            if entry_ids
            else []
        )
        allocs_by_entry: dict[uuid.UUID, list[FinancasEntryAllocation]] = {}
        for al in alloc_rows:
            allocs_by_entry.setdefault(al.entry_id, []).append(al)

        for s, e in pairs:
            base_amt = float(s.net_amount or 0.0)
            if base_amt <= 0:
                continue
            e_allocs = allocs_by_entry.get(e.id, [])
            if e_allocs:
                orig_total = float(e.original_amount or 0.0)
                if orig_total <= 0:
                    orig_total = sum(float(a.amount or 0.0) for a in e_allocs)
                if orig_total <= 0:
                    continue
                matched_any = False
                for al in e_allocs:
                    if cost_center_id and al.cost_center_id != cost_center_id:
                        continue
                    part = round(base_amt * (float(al.amount or 0.0) / orig_total), 2)
                    _accumulate_bucket(al.category_id, e.entry_type, part)
                    matched_any = True
                if matched_any:
                    processed_records += 1
            else:
                if cost_center_id and e.cost_center_id != cost_center_id:
                    continue
                _accumulate_bucket(e.category_id, e.entry_type, round(base_amt, 2))
                processed_records += 1
    else:
        comp_stmt = select(FinancasEntry).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.competence_date >= bound_from,
            FinancasEntry.competence_date <= bound_to,
            FinancasEntry.status != "cancelled",
            FinancasEntry.entry_type.in_(["payable", "receivable"]),
        )
        if cost_center_id:
            comp_stmt = comp_stmt.where(_cost_center_filter_clause(workspace_id, cost_center_id))
        entries = list((await db.scalars(comp_stmt)).all())
        entry_ids = [e.id for e in entries]
        alloc_rows = (
            list(
                (
                    await db.scalars(
                        select(FinancasEntryAllocation).where(
                            FinancasEntryAllocation.entry_id.in_(entry_ids)
                        )
                    )
                ).all()
            )
            if entry_ids
            else []
        )
        allocs_by_entry = {}
        for al in alloc_rows:
            allocs_by_entry.setdefault(al.entry_id, []).append(al)

        for e in entries:
            e_allocs = allocs_by_entry.get(e.id, [])
            if e_allocs:
                matched_any = False
                for al in e_allocs:
                    if cost_center_id and al.cost_center_id != cost_center_id:
                        continue
                    _accumulate_bucket(al.category_id, e.entry_type, round(float(al.amount or 0.0), 2))
                    matched_any = True
                if matched_any:
                    processed_records += 1
            else:
                if cost_center_id and e.cost_center_id != cost_center_id:
                    continue
                amt = float(e.original_amount or 0.0) + float(e.interest_amount or 0.0) - float(e.discount_amount or 0.0)
                _accumulate_bucket(e.category_id, e.entry_type, round(max(0.0, amt), 2))
                processed_records += 1

    def _subtree_rollup(cat_id: uuid.UUID, seen: set[uuid.UUID] | None = None) -> tuple[float, int]:
        visited = seen if seen is not None else set()
        if cat_id in visited:
            return 0.0, 0
        visited.add(cat_id)
        amt = cat_totals.get(cat_id, 0.0)
        cnt = cat_counts.get(cat_id, 0)
        for ch in children_map.get(cat_id, []):
            c_amt, c_cnt = _subtree_rollup(ch.id, visited)
            amt += c_amt
            cnt += c_cnt
        return round(amt, 2), cnt

    def _build_branch(cat: FinancasCategory) -> dict[str, Any] | None:
        total_amt, total_cnt = _subtree_rollup(cat.id)
        if total_amt <= 0 and total_cnt == 0:
            return None
        node: dict[str, Any] = {
            "category_id": str(cat.id),
            "code": cat.code,
            "name": cat.name,
            "full_path": full_path_map.get(cat.id, cat.name),
            "level": level_map.get(cat.id, 1),
            "amount": total_amt,
            "entries_count": total_cnt,
        }
        if include_subcategories:
            children_nodes: list[dict[str, Any]] = []
            for ch in children_map.get(cat.id, []):
                ch_node = _build_branch(ch)
                if ch_node is not None:
                    children_nodes.append(ch_node)
            if children_nodes:
                node["subcategories"] = children_nodes
        return node

    roots = sorted(
        [c for c in all_cats if c.parent_id is None or c.parent_id not in by_id],
        key=lambda item: _category_code_sort_key(item.code, item.name),
    )
    revenue_groups: list[dict[str, Any]] = []
    expense_groups: list[dict[str, Any]] = []
    for root in roots:
        branch = _build_branch(root)
        if branch is None:
            continue
        if root.category_type == "income":
            revenue_groups.append(branch)
        else:
            expense_groups.append(branch)

    total_revenues = round(total_revenues, 2)
    total_expenses = round(total_expenses, 2)
    net_result = round(total_revenues - total_expenses, 2)
    margin_pct = round((net_result / total_revenues) * 100.0, 2) if total_revenues > 0 else 0.0

    return {
        "period": resolved_period,
        "date_from": bound_from,
        "date_to": bound_to,
        "regime": norm_regime,
        "cost_center_id": str(cost_center_id) if cost_center_id else None,
        "records_processed": processed_records,
        "total_revenues": total_revenues,
        "total_expenses": total_expenses,
        "net_result": net_result,
        "margin_pct": margin_pct,
        "unclassified_revenues": round(unclassified_revenues, 2),
        "unclassified_expenses": round(unclassified_expenses, 2),
        "revenues": revenue_groups,
        "expenses": expense_groups,
    }


_PT_MONTH_ABBR = (
    "",
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
)

_OVERVIEW_NON_CARD_ACCOUNT_TYPES = (
    "cash",
    "checking",
    "savings",
    "investment",
    "digital_wallet",
)

_OVERVIEW_CF_WINDOWS: dict[str, tuple[int, int]] = {
    "5d": (2, 2),
    "7d": (3, 3),
    "15d": (7, 7),
    "30d": (14, 15),
}


def _format_pt_day_short(d: date) -> str:
    return f"{d.day:02d} {_PT_MONTH_ABBR[d.month]}"


def _format_pt_month_short(year: int, month: int) -> str:
    abbr = _PT_MONTH_ABBR[month].capitalize()
    return f"{abbr}/{str(year)[-2:]}"


def _shift_year_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta_months
    return total // 12, (total % 12) + 1


async def get_financas_overview(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    cash_flow_window: str = "7d",
    cash_flow_regime: str = "all",
    revenue_window: str = "6m",
    reference_date: date | None = None,
) -> FinancasOverviewResponse:
    """Consolida KPIs de A receber/A pagar, Contas financeiras, Fluxo de caixa diário e Receitas."""
    await ensure_financas_defaults(db, workspace_id)

    today = reference_date or date.today()
    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    last_day = calendar.monthrange(today.year, today.month)[1]
    month_end_iso = date(today.year, today.month, last_day).isoformat()

    cf_window = cash_flow_window if cash_flow_window in _OVERVIEW_CF_WINDOWS else "7d"
    cf_regime = cash_flow_regime if cash_flow_regime in ("all", "realized") else "all"
    rev_window = revenue_window if revenue_window in ("6m", "12m", "30d") else "6m"

    # 1. Contas financeiras ativas (Valor total exclui cartões de crédito)
    accounts_overview = await list_accounts_overview(db, workspace_id)
    active_accounts = [a for a in accounts_overview.rows if a.status]
    non_card_accounts = [
        a for a in active_accounts if a.account_type in _OVERVIEW_NON_CARD_ACCOUNT_TYPES
    ]
    non_card_account_ids = [a.id for a in non_card_accounts]
    accounts_total_balance = round(sum(float(a.current_balance or 0.0) for a in non_card_accounts), 2)

    # 2. KPIs de A receber e A pagar (consulta única sem N+1)
    kpi_stmt = select(
        FinancasEntry.entry_type,
        FinancasEntry.due_date,
        FinancasEntry.balance_amount,
    ).where(
        FinancasEntry.workspace_id == workspace_id,
        FinancasEntry.entry_type.in_(["receivable", "payable"]),
        FinancasEntry.status.in_(["pending", "partial"]),
        FinancasEntry.balance_amount > 0,
        FinancasEntry.due_date <= month_end_iso,
    )
    kpi_rows = (await db.execute(kpi_stmt)).all()

    buckets: dict[str, dict[str, float | int]] = {
        "receivable": {
            "overdue": 0.0,
            "due_today": 0.0,
            "rest_of_month": 0.0,
            "overdue_count": 0,
            "due_today_count": 0,
            "rest_of_month_count": 0,
        },
        "payable": {
            "overdue": 0.0,
            "due_today": 0.0,
            "rest_of_month": 0.0,
            "overdue_count": 0,
            "due_today_count": 0,
            "rest_of_month_count": 0,
        },
    }
    for entry_type, due_date, balance_amount in kpi_rows:
        target = buckets.get(entry_type)
        if target is None or not due_date:
            continue
        amt = float(balance_amount or 0.0)
        if due_date < today_iso:
            target["overdue"] = float(target["overdue"]) + amt
            target["overdue_count"] = int(target["overdue_count"]) + 1
        elif due_date == today_iso:
            target["due_today"] = float(target["due_today"]) + amt
            target["due_today_count"] = int(target["due_today_count"]) + 1
        elif due_date <= month_end_iso:
            target["rest_of_month"] = float(target["rest_of_month"]) + amt
            target["rest_of_month_count"] = int(target["rest_of_month_count"]) + 1

    def _build_side(key: str) -> FinancasOverviewSideSummary:
        b = buckets[key]
        return FinancasOverviewSideSummary(
            overdue=round(float(b["overdue"]), 2),
            due_today=round(float(b["due_today"]), 2),
            rest_of_month=round(float(b["rest_of_month"]), 2),
            overdue_count=int(b["overdue_count"]),
            due_today_count=int(b["due_today_count"]),
            rest_of_month_count=int(b["rest_of_month_count"]),
            today_iso=today_iso,
            tomorrow_iso=tomorrow_iso,
            month_end_iso=month_end_iso,
        )

    # 3. Fluxo de caixa diário (alinhado ao saldo das contas de caixa/banco/carteira)
    days_before, days_after = _OVERVIEW_CF_WINDOWS[cf_window]
    cf_start = today - timedelta(days=days_before)
    cf_end = today + timedelta(days=days_after)
    cf_start_iso = cf_start.isoformat()
    cf_end_iso = cf_end.isoformat()

    base_initial = sum(float(a.initial_balance or 0.0) for a in non_card_accounts)
    prior_in = 0.0
    prior_out = 0.0
    daily_inflows: dict[str, float] = {}
    daily_outflows: dict[str, float] = {}

    if non_card_account_ids:
        prior_stmt = (
            select(
                FinancasEntry.entry_type,
                func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
            )
            .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
            .where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.account_id.in_(non_card_account_ids),
                FinancasSettlement.settlement_date < cf_start_iso,
                FinancasEntry.status != "cancelled",
            )
            .group_by(FinancasEntry.entry_type)
        )
        prior_rows = (await db.execute(prior_stmt)).all()
        prior_in = sum(
            float(amt or 0.0)
            for etype, amt in prior_rows
            if etype in ("receivable", "transfer_in")
        )
        prior_out = sum(
            float(amt or 0.0)
            for etype, amt in prior_rows
            if etype in ("payable", "transfer_out")
        )

        win_r_stmt = (
            select(
                FinancasSettlement.settlement_date,
                FinancasEntry.entry_type,
                func.coalesce(func.sum(FinancasSettlement.net_amount), 0.0),
            )
            .join(FinancasEntry, FinancasEntry.id == FinancasSettlement.entry_id)
            .where(
                FinancasSettlement.workspace_id == workspace_id,
                FinancasSettlement.account_id.in_(non_card_account_ids),
                FinancasSettlement.settlement_date >= cf_start_iso,
                FinancasSettlement.settlement_date <= cf_end_iso,
                FinancasEntry.status != "cancelled",
            )
            .group_by(FinancasSettlement.settlement_date, FinancasEntry.entry_type)
        )
        for s_date, etype, amt in (await db.execute(win_r_stmt)).all():
            if not s_date:
                continue
            val = float(amt or 0.0)
            if etype in ("receivable", "transfer_in"):
                daily_inflows[s_date] = daily_inflows.get(s_date, 0.0) + val
            else:
                daily_outflows[s_date] = daily_outflows.get(s_date, 0.0) + val

    if cf_regime == "all":
        card_account_ids = [
            a.id for a in active_accounts if a.account_type == "credit_card"
        ]
        win_p_stmt = (
            select(
                FinancasEntry.due_date,
                FinancasEntry.entry_type,
                func.coalesce(func.sum(FinancasEntry.balance_amount), 0.0),
            )
            .where(
                FinancasEntry.workspace_id == workspace_id,
                FinancasEntry.entry_type.in_(["receivable", "payable"]),
                FinancasEntry.status.in_(["pending", "partial"]),
                FinancasEntry.balance_amount > 0,
                FinancasEntry.due_date >= cf_start_iso,
                FinancasEntry.due_date <= cf_end_iso,
            )
        )
        if card_account_ids:
            win_p_stmt = win_p_stmt.where(
                or_(
                    FinancasEntry.account_id.is_(None),
                    FinancasEntry.account_id.not_in(card_account_ids),
                )
            )
        win_p_stmt = win_p_stmt.group_by(FinancasEntry.due_date, FinancasEntry.entry_type)
        for d_date, etype, amt in (await db.execute(win_p_stmt)).all():
            if not d_date:
                continue
            val = float(amt or 0.0)
            if etype == "receivable":
                daily_inflows[d_date] = daily_inflows.get(d_date, 0.0) + val
            elif etype == "payable":
                daily_outflows[d_date] = daily_outflows.get(d_date, 0.0) + val

    running_balance = round(base_initial + prior_in - prior_out, 2)
    cash_flow_points: list[FinancasOverviewCashFlowPoint] = []
    cursor = cf_start
    while cursor <= cf_end:
        d_iso = cursor.isoformat()
        inf = round(daily_inflows.get(d_iso, 0.0), 2)
        outf = round(daily_outflows.get(d_iso, 0.0), 2)
        running_balance = round(running_balance + inf - outf, 2)
        cash_flow_points.append(
            FinancasOverviewCashFlowPoint(
                date=d_iso,
                label=_format_pt_day_short(cursor),
                inflows=inf,
                outflows=outf,
                balance=running_balance,
            )
        )
        cursor += timedelta(days=1)

    # 4. Gráfico de Receitas / Faturamento (competência, fallback due_date)
    ref_date_expr = func.coalesce(FinancasEntry.competence_date, FinancasEntry.due_date)
    if rev_window == "30d":
        rev_start = today - timedelta(days=29)
        rev_start_iso = rev_start.isoformat()
        rev_end_iso = today_iso
        rev_stmt = select(
            ref_date_expr,
            FinancasEntry.original_amount,
        ).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.entry_type == "receivable",
            FinancasEntry.status != "cancelled",
            ref_date_expr >= rev_start_iso,
            ref_date_expr <= rev_end_iso,
        )
        rev_by_day: dict[str, float] = {}
        for ref_val, amt in (await db.execute(rev_stmt)).all():
            if not ref_val:
                continue
            k = str(ref_val)[:10]
            rev_by_day[k] = rev_by_day.get(k, 0.0) + float(amt or 0.0)

        revenue_points: list[FinancasOverviewRevenuePoint] = []
        r_cursor = rev_start
        while r_cursor <= today:
            k = r_cursor.isoformat()
            revenue_points.append(
                FinancasOverviewRevenuePoint(
                    key=k,
                    label=_format_pt_day_short(r_cursor),
                    amount=round(rev_by_day.get(k, 0.0), 2),
                )
            )
            r_cursor += timedelta(days=1)
    else:
        months_count = 12 if rev_window == "12m" else 6
        start_year, start_month = _shift_year_month(today.year, today.month, -(months_count - 1))
        rev_start_iso = date(start_year, start_month, 1).isoformat()
        rev_end_iso = month_end_iso

        rev_stmt = select(
            ref_date_expr,
            FinancasEntry.original_amount,
        ).where(
            FinancasEntry.workspace_id == workspace_id,
            FinancasEntry.entry_type == "receivable",
            FinancasEntry.status != "cancelled",
            ref_date_expr >= rev_start_iso,
            ref_date_expr <= rev_end_iso,
        )
        rev_by_month: dict[str, float] = {}
        for ref_val, amt in (await db.execute(rev_stmt)).all():
            if not ref_val:
                continue
            k = str(ref_val)[:7]
            rev_by_month[k] = rev_by_month.get(k, 0.0) + float(amt or 0.0)

        revenue_points = []
        for idx in range(months_count):
            y, m = _shift_year_month(start_year, start_month, idx)
            k = f"{y:04d}-{m:02d}"
            revenue_points.append(
                FinancasOverviewRevenuePoint(
                    key=k,
                    label=_format_pt_month_short(y, m),
                    amount=round(rev_by_month.get(k, 0.0), 2),
                )
            )

    return FinancasOverviewResponse(
        generated_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        receivable=_build_side("receivable"),
        payable=_build_side("payable"),
        accounts_total_balance=accounts_total_balance,
        accounts=active_accounts,
        cash_flow_window=cf_window,
        cash_flow_regime=cf_regime,
        cash_flow_points=cash_flow_points,
        revenue_window=rev_window,
        revenue_points=revenue_points,
    )
