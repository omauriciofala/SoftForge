import hashlib
import hmac
import os
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.database import get_db
from src.core.errors import AppException, ForbiddenException
from src.slices.auth.dependencies import get_current_user
from src.slices.auth.models import User
from src.slices.billing.models import BillingTargetType
from src.slices.billing.schemas import (
    CheckoutRequest,
    CheckoutResponse,
    InvoiceResponse,
    PlanDefinitionResponse,
    SubscriptionResponse,
)
from src.slices.billing.service import (
    create_checkout,
    get_available_plans,
    get_or_create_subscription,
    process_mercadopago_webhook,
)
from src.slices.workspaces.models import ROLE_HIERARCHY, WorkspaceMember, WorkspaceRole

router = APIRouter(
    prefix="/billing",
    tags=["Assinaturas & Faturamento (Mercado Pago)"],
)


async def _verify_billing_workspace_access(
    session: AsyncSession,
    current_user: User,
    workspace_id: uuid.UUID | None,
    min_role: WorkspaceRole,
) -> None:
    if workspace_id is None or current_user.is_superuser:
        return
    stmt = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == current_user.id,
    )
    member = (await session.execute(stmt)).scalar_one_or_none()
    if not member:
        raise ForbiddenException(message="Você não é membro deste workspace.")
    if ROLE_HIERARCHY.get(member.role, 0) < ROLE_HIERARCHY.get(min_role, 0):
        raise ForbiddenException(
            message=f"Esta ação de faturamento requer papel mínimo '{min_role.value}'."
        )


def _verify_mercadopago_webhook_signature(
    request: Request,
    raw_body: bytes,
    payload: dict[str, Any],
) -> None:
    secret = (os.environ.get("MERCADOPAGO_WEBHOOK_SECRET") or "").strip()
    if settings.ENVIRONMENT == "production" and not secret:
        raise AppException(
            message="Webhook do Mercado Pago não configurado em ambiente de produção.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="BILLING_WEBHOOK_NOT_CONFIGURED",
        )
    if not secret:
        return

    # 1. Padrão oficial Mercado Pago: header x-signature="ts=...,v1=..."
    x_sig = (request.headers.get("x-signature") or "").strip()
    if x_sig:
        parts: dict[str, str] = {}
        for item in x_sig.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip().lower()] = v.strip()
        ts = parts.get("ts", "")
        v1 = parts.get("v1", "")
        raw_data = payload.get("data")
        data_obj: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
        data_id = str(data_obj.get("id") or request.query_params.get("data.id") or payload.get("id") or "")
        req_id = (request.headers.get("x-request-id") or "").strip()
        if ts and v1 and data_id:
            manifest = f"id:{data_id};request-id:{req_id};ts:{ts};"
            expected = hmac.new(secret.encode("utf-8"), manifest.encode("utf-8"), hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected, v1):
                return

    # 2. Alternativa HMAC-SHA256 sobre raw body (x-webhook-signature)
    body_sig = (request.headers.get("x-webhook-signature") or "").strip().removeprefix("sha256=")
    if body_sig:
        expected_body = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected_body, body_sig):
            return

    raise AppException(
        message="Assinatura HMAC do webhook Mercado Pago ausente ou inválida.",
        status_code=status.HTTP_401_UNAUTHORIZED,
        code="INVALID_WEBHOOK_SIGNATURE",
    )


@router.get(
    "/plans",
    response_model=list[PlanDefinitionResponse],
    summary="Listar Planos Disponíveis",
    description="Retorna a lista de planos (Free, Pro, Enterprise), preços e limites de quotas vigentes.",
)
async def list_plans() -> list[PlanDefinitionResponse]:
    return get_available_plans()


@router.get(
    "/subscription",
    response_model=SubscriptionResponse,
    summary="Consultar Assinatura Vigente",
    description="Retorna o status, plano e limites de quotas do Workspace ou Usuário autenticado.",
)
async def get_subscription(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    workspace_id: uuid.UUID | None = Query(None, description="ID do workspace a consultar"),
) -> SubscriptionResponse:
    await _verify_billing_workspace_access(session, current_user, workspace_id, WorkspaceRole.VIEWER)
    target_type = BillingTargetType.WORKSPACE if workspace_id else BillingTargetType.PERSONAL
    subscription = await get_or_create_subscription(
        session=session,
        user_id=current_user.id,
        workspace_id=workspace_id,
        target_type=target_type,
    )
    return SubscriptionResponse.model_validate(subscription)


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar Checkout de Assinatura (Pix / Boleto / Cartão)",
    description="Emite fatura e dados de pagamento via Mercado Pago (QR Code Pix Copia e Cola ou código de barras).",
)
async def checkout(
    request_data: CheckoutRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> CheckoutResponse:
    if request_data.target_type == BillingTargetType.WORKSPACE and request_data.workspace_id is None:
        raise AppException(
            message="workspace_id é obrigatório para assinaturas de workspace.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="WORKSPACE_ID_REQUIRED",
        )
    if request_data.workspace_id is not None:
        await _verify_billing_workspace_access(
            session, current_user, request_data.workspace_id, WorkspaceRole.ADMIN
        )
    subscription, invoice, message = await create_checkout(
        session=session,
        user_id=current_user.id,
        request=request_data,
    )

    return CheckoutResponse(
        subscription=SubscriptionResponse.model_validate(subscription),
        invoice=InvoiceResponse.model_validate(invoice),
        message=message,
    )


@router.post(
    "/webhooks/mercadopago",
    status_code=status.HTTP_200_OK,
    summary="Webhook de Notificações do Mercado Pago",
    description="Recebe notificações assíncronas de pagamentos Pix, Boleto ou Cartão para ativar assinaturas.",
)
async def mercadopago_webhook(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    raw_body = await request.body()
    payload: dict[str, Any] = await request.json()
    _verify_mercadopago_webhook_signature(request, raw_body, payload)
    success = await process_mercadopago_webhook(session=session, payload=payload)
    return {"received": True, "processed": success}
