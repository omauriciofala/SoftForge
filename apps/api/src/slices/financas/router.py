import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.financas.pdf_service import (
    generate_settlements_report_pdf,
    sanitize_filename_token,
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
    FinancasEntryCreate,
    FinancasEntryDetailResponse,
    FinancasEntryUpdate,
    FinancasOverviewResponse,
    FinancasPartyCreate,
    FinancasPartyResponse,
    FinancasPersonEntryCreate,
    FinancasPersonOverviewResponse,
    FinancasSettlementCreate,
    FinancasSettlementsListResponse,
    FinancasSettlementUpdate,
    FinancasStatementResponse,
    FinancasTagCreate,
    FinancasTagResponse,
    FinancasTransferRequest,
)
from src.slices.financas.service import (
    create_account,
    create_category,
    create_cost_center,
    create_direct_movement,
    create_entry,
    create_party,
    create_person_entry,
    create_tag,
    delete_account,
    delete_category,
    delete_cost_center,
    delete_entry,
    delete_settlement,
    get_cash_flow,
    get_entry_detail,
    get_financas_overview,
    get_person_financial_overview,
    get_statement,
    list_accounts_overview,
    list_categories,
    list_cost_centers,
    list_entries,
    list_parties,
    list_settlements,
    register_settlement,
    sync_parties_from_conversa,
    transfer_between_accounts,
    update_account,
    update_category,
    update_cost_center,
    update_entry,
    update_settlement,
)
from src.slices.themes.service import ThemeService
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/financas",
    tags=["Finanças (Fluxo de Caixa, Extrato, Contas a Pagar/Receber)"],
)


# 0. Visão Geral (/fin/inicio)
@router.get("/overview", response_model=FinancasOverviewResponse)
async def financas_overview_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    cash_flow_window: str = Query(default="7d"),
    cash_flow_regime: str = Query(default="all"),
    revenue_window: str = Query(default="6m"),
) -> FinancasOverviewResponse:
    return await get_financas_overview(
        db=db,
        workspace_id=workspace_id,
        cash_flow_window=cash_flow_window,
        cash_flow_regime=cash_flow_regime,
        revenue_window=revenue_window,
    )


# 1. Fluxo de Caixa (/app/financas/fluxo-de-caixa)
@router.get("/cash-flow", response_model=FinancasCashFlowResponse)
async def financas_cash_flow_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    period: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    regime: str = Query(default="all"),
    situation: str = Query(default="all"),
    direction: str = Query(default="all"),
    account_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    cost_center_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> FinancasCashFlowResponse:
    return await get_cash_flow(
        db=db,
        workspace_id=workspace_id,
        period=period,
        date_from=date_from,
        date_to=date_to,
        regime=regime,
        situation=situation,
        direction=direction,
        account_id=account_id,
        category_id=category_id,
        cost_center_id=cost_center_id,
        q=q,
    )


# 2. Extrato de Movimentações (/app/financas/extrato)
@router.get("/statement", response_model=FinancasStatementResponse)
async def financas_statement_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    period: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    account_id: uuid.UUID | None = Query(default=None),
    direction: str = Query(default="all"),
    category_id: uuid.UUID | None = Query(default=None),
    cost_center_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> FinancasStatementResponse:
    return await get_statement(
        db=db,
        workspace_id=workspace_id,
        period=period,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        direction=direction,
        category_id=category_id,
        cost_center_id=cost_center_id,
        q=q,
    )


@router.post("/statement/direct-movement")
async def financas_direct_movement_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasDirectMovementRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await create_direct_movement(db, workspace_id, payload)


# 3. Contas a Pagar e Contas a Receber (/app/financas/contas-a-pagar | /contas-a-receber)
@router.get("/entries", response_model=FinancasEntriesListResponse)
async def financas_list_entries_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    entry_type: str = Query(
        default="payable",
        description="Filtro de tipo: payable | receivable | all | transfers | recurring",
    ),
    period: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    status_tab: str = Query(default="all"),
    account_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    cost_center_id: uuid.UUID | None = Query(default=None),
    party_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> FinancasEntriesListResponse:
    return await list_entries(
        db=db,
        workspace_id=workspace_id,
        entry_type=entry_type,
        period=period,
        date_from=date_from,
        date_to=date_to,
        status_tab=status_tab,
        account_id=account_id,
        category_id=category_id,
        cost_center_id=cost_center_id,
        party_id=party_id,
        q=q,
    )


@router.post("/entries")
async def financas_create_entry_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasEntryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await create_entry(db, workspace_id, payload)


@router.get("/entries/{entry_id}", response_model=FinancasEntryDetailResponse)
async def financas_get_entry_detail_endpoint(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
) -> FinancasEntryDetailResponse:
    return await get_entry_detail(db, workspace_id, entry_id)


@router.patch("/entries/{entry_id}")
async def financas_update_entry_endpoint(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: FinancasEntryUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await update_entry(db, workspace_id, entry_id, payload)


@router.delete("/entries/{entry_id}")
async def financas_delete_entry_endpoint(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
    delete_future_group: bool = Query(default=False),
) -> dict[str, Any]:
    return await delete_entry(db, workspace_id, entry_id, delete_future_group)


@router.get("/settlements", response_model=FinancasSettlementsListResponse)
async def financas_list_settlements_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    tab: str = Query(
        default="all",
        description="Aba de lançamentos: all | receivable | payable | transfers",
    ),
    period: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    settlement_kind: str = Query(
        default="all",
        description="Tipo de baixa: all | full | partial | direct",
    ),
    account_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    cost_center_id: uuid.UUID | None = Query(default=None),
    party_id: uuid.UUID | None = Query(default=None),
    payment_method_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> FinancasSettlementsListResponse:
    return await list_settlements(
        db=db,
        workspace_id=workspace_id,
        tab=tab,
        period=period,
        date_from=date_from,
        date_to=date_to,
        settlement_kind=settlement_kind,
        account_id=account_id,
        category_id=category_id,
        cost_center_id=cost_center_id,
        party_id=party_id,
        payment_method_id=payment_method_id,
        q=q,
    )


@router.get(
    "/settlements/report.pdf",
    summary="Gerar relatório PDF de lançamentos filtrados",
    responses={200: {"content": {"application/pdf": {}}}},
)
async def financas_settlements_report_pdf_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    current_user: Annotated[User, Depends(get_current_user)],
    tab: str = Query(
        default="all",
        description="Aba de lançamentos: all | receivable | payable | transfers",
    ),
    period: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    settlement_kind: str = Query(
        default="all",
        description="Tipo de baixa: all | full | partial | direct",
    ),
    account_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    cost_center_id: uuid.UUID | None = Query(default=None),
    party_id: uuid.UUID | None = Query(default=None),
    payment_method_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None),
) -> Response:
    _ = membership
    data = await list_settlements(
        db=db,
        workspace_id=workspace_id,
        tab=tab,
        period=period,
        date_from=date_from,
        date_to=date_to,
        settlement_kind=settlement_kind,
        account_id=account_id,
        category_id=category_id,
        cost_center_id=cost_center_id,
        party_id=party_id,
        payment_method_id=payment_method_id,
        q=q,
    )
    tenant_profile = await ThemeService.get_tenant_profile(db, workspace_id)
    theme_cfg = await ThemeService.evaluate_workspace_theme(db, workspace_id)
    emitted_by = (current_user.full_name or current_user.email or "Operador").strip()
    pdf_bytes = generate_settlements_report_pdf(
        rows=data.rows,
        metrics=data.metrics,
        filters=data.filters,
        deps=data.deps,
        tenant_profile=tenant_profile,
        emitted_by=emitted_by,
        primary_color=theme_cfg.custom_primary_color,
    )
    safe_period = sanitize_filename_token(str(data.filters.get("period") or period or "geral"))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="relatorio-lancamentos-{safe_period}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/entries/{entry_id}/settlements")
async def financas_register_settlement_endpoint(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: FinancasSettlementCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await register_settlement(db, workspace_id, entry_id, payload)


@router.patch("/settlements/{settlement_id}")
async def financas_update_settlement_endpoint(
    workspace_id: uuid.UUID,
    settlement_id: uuid.UUID,
    payload: FinancasSettlementUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await update_settlement(db, workspace_id, settlement_id, payload)


@router.delete("/settlements/{settlement_id}")
async def financas_delete_settlement_endpoint(
    workspace_id: uuid.UUID,
    settlement_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await delete_settlement(db, workspace_id, settlement_id)


# 4. Contas & Carteiras (/app/financas/contas)
@router.get("/accounts", response_model=FinancasAccountsOverviewResponse)
async def financas_list_accounts_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    account_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> FinancasAccountsOverviewResponse:
    return await list_accounts_overview(db, workspace_id, account_type, q)


@router.post("/accounts", response_model=FinancasAccountResponse)
async def financas_create_account_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasAccountCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasAccountResponse:
    return await create_account(db, workspace_id, payload)


@router.patch("/accounts/{account_id}", response_model=FinancasAccountResponse)
async def financas_update_account_endpoint(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: FinancasAccountUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasAccountResponse:
    return await update_account(db, workspace_id, account_id, payload)


@router.delete("/accounts/{account_id}")
async def financas_delete_account_endpoint(
    workspace_id: uuid.UUID,
    account_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await delete_account(db, workspace_id, account_id)


@router.post("/accounts/transfer")
async def financas_transfer_accounts_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasTransferRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await transfer_between_accounts(db, workspace_id, payload)


# 5. Categorias Financeiras (/app/financas/categorias)
@router.get("/categories", response_model=list[FinancasCategoryResponse])
async def financas_list_categories_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    category_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[FinancasCategoryResponse]:
    return await list_categories(db, workspace_id, category_type, q)


@router.post("/categories", response_model=FinancasCategoryResponse)
async def financas_create_category_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasCategoryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasCategoryResponse:
    return await create_category(db, workspace_id, payload)


@router.patch("/categories/{category_id}", response_model=FinancasCategoryResponse)
async def financas_update_category_endpoint(
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: FinancasCategoryUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasCategoryResponse:
    return await update_category(db, workspace_id, category_id, payload)


@router.delete("/categories/{category_id}")
async def financas_delete_category_endpoint(
    workspace_id: uuid.UUID,
    category_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await delete_category(db, workspace_id, category_id)


# 6. Centros de Custo (/app/financas/centros-de-custo)
@router.get("/cost-centers", response_model=list[FinancasCostCenterResponse])
async def financas_list_cost_centers_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    q: str | None = Query(default=None),
) -> list[FinancasCostCenterResponse]:
    return await list_cost_centers(db, workspace_id, q)


@router.post("/cost-centers", response_model=FinancasCostCenterResponse)
async def financas_create_cost_center_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasCostCenterCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasCostCenterResponse:
    return await create_cost_center(db, workspace_id, payload)


@router.patch("/cost-centers/{cost_center_id}", response_model=FinancasCostCenterResponse)
async def financas_update_cost_center_endpoint(
    workspace_id: uuid.UUID,
    cost_center_id: uuid.UUID,
    payload: FinancasCostCenterUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasCostCenterResponse:
    return await update_cost_center(db, workspace_id, cost_center_id, payload)


@router.delete("/cost-centers/{cost_center_id}")
async def financas_delete_cost_center_endpoint(
    workspace_id: uuid.UUID,
    cost_center_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await delete_cost_center(db, workspace_id, cost_center_id)


# 7. Favorecidos, Fornecedores, Clientes e Tags
@router.get("/parties", response_model=list[FinancasPartyResponse])
async def financas_list_parties_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    role: str | None = Query(default=None),
    q: str | None = Query(default=None),
) -> list[FinancasPartyResponse]:
    return await list_parties(db, workspace_id, role, q)


@router.post("/parties", response_model=FinancasPartyResponse)
async def financas_create_party_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasPartyCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasPartyResponse:
    return await create_party(db, workspace_id, payload)


@router.post("/parties/sync-conversa")
async def financas_sync_parties_conversa_endpoint(
    workspace_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await sync_parties_from_conversa(db, workspace_id)


@router.post("/tags", response_model=FinancasTagResponse)
async def financas_create_tag_endpoint(
    workspace_id: uuid.UUID,
    payload: FinancasTagCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> FinancasTagResponse:
    return await create_tag(db, workspace_id, payload)


# 8. Resumo Financeiro e Lançamentos por Pessoa (/crm/inbox & /pessoas)
@router.get("/person/{person_id}/overview", response_model=FinancasPersonOverviewResponse)
async def financas_person_overview_endpoint(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.VIEWER)),
    ],
    summary_only: bool = Query(default=False),
) -> FinancasPersonOverviewResponse:
    return await get_person_financial_overview(
        db=db,
        workspace_id=workspace_id,
        person_id=person_id,
        summary_only=summary_only,
    )


@router.post("/person/{person_id}/entries")
async def financas_create_person_entry_endpoint(
    workspace_id: uuid.UUID,
    person_id: uuid.UUID,
    payload: FinancasPersonEntryCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[
        WorkspaceMember,
        Depends(require_workspace_role(WorkspaceRole.MEMBER)),
    ],
) -> dict[str, Any]:
    return await create_person_entry(
        db=db,
        workspace_id=workspace_id,
        person_id=person_id,
        payload=payload,
    )
