import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import TestingSessionLocal
from src.core.flight_recorder import FlightRecorder, generate_incident_id
from src.core.queue.client import get_fake_queue
from src.core.queue.tasks import record_audit_log_task
from src.slices.audit.service import (
    create_system_incident,
    get_system_incident,
    list_audit_logs,
    list_system_incidents,
)


@pytest.mark.asyncio
async def test_audit_log_enqueued_on_login(client: AsyncClient) -> None:
    """Verifica se o login do usuário enfileira assincronamente o evento de auditoria."""
    fake_queue = get_fake_queue()
    fake_queue.clear()

    # 1. Cadastro
    email = f"audit_user_{uuid.uuid4().hex[:6]}@softforge.com"
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": "Audit User"},
    )
    assert reg_resp.status_code == 201

    # 2. Login
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login_resp.status_code == 200

    # 3. Validação na fila
    audit_job = next(
        (j for j in fake_queue.jobs if j["function"] == "record_audit_log_task"),
        None,
    )
    assert audit_job is not None
    assert audit_job["kwargs"]["action"] == "auth.login"
    assert audit_job["kwargs"]["user_email"] == email
    assert audit_job["kwargs"]["resource_type"] == "user"


@pytest.mark.asyncio
async def test_record_audit_log_task_persists(db_session: AsyncSession) -> None:
    """Valida execução da task do Arq persistindo registro imutável no banco de dados."""
    workspace_id = uuid.uuid4()
    user_id = uuid.uuid4()
    ctx = {"session_maker": TestingSessionLocal}

    task_res = await record_audit_log_task(
        ctx=ctx,
        workspace_id=str(workspace_id),
        user_id=str(user_id),
        user_email="compliance@softforge.com",
        action="workspace.settings.updated",
        resource_type="workspace",
        resource_id=str(workspace_id),
        ip_address="192.168.1.100",
        user_agent="SoftForgeAgent/1.0",
    )
    assert task_res["status"] == "recorded"
    assert task_res["action"] == "workspace.settings.updated"

    # Consulta no banco
    items, total = await list_audit_logs(db_session, workspace_id)
    assert total == 1
    assert items[0].action == "workspace.settings.updated"
    assert items[0].user_email == "compliance@softforge.com"
    assert items[0].ip_address == "192.168.1.100"


@pytest.mark.asyncio
async def test_audit_logs_rbac_and_api(client: AsyncClient) -> None:
    """Verifica proteção RBAC (mínimo Admin/Owner) para consulta de logs de auditoria."""
    # 1. Usuário 1 cria workspace (torna-se Owner)
    owner_email = f"owner_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "Owner User"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_token = login_res.json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Compliance Workspace", "slug": f"compliance-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    assert ws_res.status_code == 201
    workspace_id = ws_res.json()["id"]

    # 2. Persiste 2 logs diretamente para o workspace
    ctx = {"session_maker": TestingSessionLocal}
    await record_audit_log_task(
        ctx=ctx,
        workspace_id=str(workspace_id),
        action="project.created",
        resource_type="project",
    )
    await record_audit_log_task(
        ctx=ctx,
        workspace_id=str(workspace_id),
        action="member.invited",
        resource_type="workspace_member",
    )

    # 3. Owner consulta logs (200 OK)
    get_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/audit-logs",
        headers=owner_headers,
    )
    assert get_res.status_code == 200
    data = get_res.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2

    # 4. Outro usuário sem acesso tenta consultar (403 Forbidden)
    stranger_email = f"stranger_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": stranger_email, "password": "Password123!", "full_name": "Stranger"},
    )
    stranger_login = await client.post(
        "/api/v1/auth/login",
        json={"email": stranger_email, "password": "Password123!"},
    )
    stranger_headers = {"Authorization": f"Bearer {stranger_login.json()['access_token']}"}

    forbidden_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/audit-logs",
        headers=stranger_headers,
    )
    assert forbidden_res.status_code == 403


@pytest.mark.asyncio
async def test_flight_recorder_buffer_and_sanitization() -> None:
    """Verifica isolamento, capacidade circular e sanitização do Flight Recorder."""
    recorder = FlightRecorder(request_id="req-test-123", capacity=3)

    # 1. Registro de logs com dados sensíveis
    recorder.record("INFO", "Iniciando processamento")
    recorder.record("DEBUG", "Payload contém Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.secret")
    recorder.record("WARNING", "Chave api_key com valor confidencial")

    records = recorder.get_records()
    assert len(records) == 3
    # Verifica sanitização do token Bearer
    assert "Bearer [REDACTED]" in records[1]["message"]

    # 2. Testa estouro da capacidade máxima (ring buffer circular descarta o mais antigo)
    recorder.record("ERROR", "Erro crítico final")
    records = recorder.get_records()
    assert len(records) == 3
    assert records[0]["message"] == "Payload contém Authorization: Bearer [REDACTED]"
    assert records[2]["message"] == "Erro crítico final"

    # 3. Limpeza do buffer
    recorder.clear()
    assert len(recorder.get_records()) == 0


@pytest.mark.asyncio
async def test_system_incident_creation_and_retrieval(db_session: AsyncSession) -> None:
    """Verifica criação, persistência e sanitização de incidentes no banco de dados."""
    workspace_id = uuid.uuid4()
    incident_id = generate_incident_id()

    raw_logs = [
        {"timestamp": "2026-10-13T12:00:00Z", "level": "DEBUG", "message": "Iniciando com token Bearer abc123def456"},
        {"timestamp": "2026-10-13T12:00:01Z", "level": "ERROR", "message": "Falha de conexão com secret: s3cr3t!"},
    ]

    incident = await create_system_incident(
        session=db_session,
        incident_id=incident_id,
        incident_type="EXCEPTION_500",
        status_code=500,
        duration_ms=125.4,
        method="POST",
        path="/api/v1/workspaces/test/deploy",
        flight_logs=raw_logs,
        error_type="ValueError",
        error_message="Erro com password e Bearer mytoken999",
        workspace_id=workspace_id,
    )

    assert incident.incident_id == incident_id
    assert incident.incident_type == "EXCEPTION_500"
    assert incident.status_code == 500
    assert "Bearer [REDACTED]" in incident.error_message
    assert "Bearer [REDACTED]" in incident.flight_logs[0]["message"]

    # Busca por ID e listagem
    fetched = await get_system_incident(db_session, incident_id=incident_id, workspace_id=workspace_id)
    assert fetched is not None
    assert fetched.incident_id == incident_id

    items, total = await list_system_incidents(db_session, workspace_id=workspace_id)
    assert total == 1
    assert items[0].incident_id == incident_id


@pytest.mark.asyncio
async def test_system_incidents_api_rbac(client: AsyncClient, db_session: AsyncSession) -> None:
    """Verifica consulta de incidentes via API protegida por RBAC (Admin/Owner)."""
    # 1. Usuário cria workspace (Owner)
    owner_email = f"owner_inc_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": owner_email, "password": "Password123!", "full_name": "Incident Owner"},
    )
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "Password123!"},
    )
    owner_token = login_res.json()["access_token"]
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    ws_res = await client.post(
        "/api/v1/workspaces",
        json={"name": "Incidents Workspace", "slug": f"incidents-{uuid.uuid4().hex[:6]}"},
        headers=owner_headers,
    )
    workspace_id = ws_res.json()["id"]

    # 2. Cria 2 incidentes no workspace
    inc1 = generate_incident_id()
    inc2 = generate_incident_id()
    await create_system_incident(
        session=db_session,
        incident_id=inc1,
        incident_type="EXCEPTION_500",
        status_code=500,
        duration_ms=45.2,
        method="POST",
        path="/api/v1/projects",
        flight_logs=[{"level": "ERROR", "message": "Crash"}],
        workspace_id=uuid.UUID(workspace_id),
    )
    await create_system_incident(
        session=db_session,
        incident_id=inc2,
        incident_type="SLOW_REQUEST",
        status_code=200,
        duration_ms=1450.8,
        method="GET",
        path="/api/v1/dashboard",
        flight_logs=[{"level": "WARNING", "message": "Slow query"}],
        workspace_id=uuid.UUID(workspace_id),
    )

    # 3. Owner consulta lista de incidentes
    res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/incidents",
        headers=owner_headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2

    # 4. Owner consulta detalhes do incidente inc1
    detail_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/incidents/{inc1}",
        headers=owner_headers,
    )
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["incident_id"] == inc1
    assert detail["incident_type"] == "EXCEPTION_500"
    assert len(detail["flight_logs"]) == 1

    # 5. Outro usuário não membro é rejeitado com 403 Forbidden
    stranger_email = f"stranger_inc_{uuid.uuid4().hex[:6]}@softforge.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": stranger_email, "password": "Password123!", "full_name": "Stranger"},
    )
    stranger_login = await client.post(
        "/api/v1/auth/login",
        json={"email": stranger_email, "password": "Password123!"},
    )
    stranger_token = stranger_login.json()["access_token"]
    stranger_headers = {"Authorization": f"Bearer {stranger_token}"}

    forbidden_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/incidents",
        headers=stranger_headers,
    )
    assert forbidden_res.status_code == 403

    # 6. Consultar relatórios do Observador (auto-seed na primeira leitura) e disparar nova observação sob demanda
    obs_list_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/observer/reports",
        headers=owner_headers,
    )
    assert obs_list_res.status_code == 200
    obs_data = obs_list_res.json()
    assert obs_data["total"] >= 1
    assert obs_data["latest"] is not None
    assert "summary_prod" in obs_data["latest"]
    assert "summary_observe" in obs_data["latest"]
    assert "summary_dev" in obs_data["latest"]

    obs_run_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/observer/run",
        json={"trigger_source": "manual_ui"},
        headers=owner_headers,
    )
    assert obs_run_res.status_code == 201
    run_report = obs_run_res.json()
    assert run_report["trigger_source"] == "manual_ui"
    assert isinstance(run_report["priorities"], list)

