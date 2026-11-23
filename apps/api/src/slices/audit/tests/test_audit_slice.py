import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import TestingSessionLocal
from src.core.flight_recorder import FlightRecorder, generate_incident_id
from src.core.queue.client import get_fake_queue
from src.core.queue.tasks import record_audit_log_task
from src.slices.audit.service import (
    _infer_slice_from_path,
    create_system_incident,
    get_system_incident,
    list_audit_logs,
    list_system_incidents,
    run_observer_scan,
)
from src.slices.auth.models import User
from src.slices.workspaces.models import Workspace


async def _create_test_workspace(
    db_session: AsyncSession,
    *,
    commit: bool = False,
) -> tuple[User, Workspace]:
    suffix = uuid.uuid4().hex[:8]
    user = User(
        email=f"audit_{suffix}@softforge.com",
        full_name="Audit Test User",
    )
    db_session.add(user)
    await db_session.flush()
    workspace = Workspace(
        name=f"Audit WS {suffix}",
        slug=f"audit-ws-{suffix}",
        owner_id=user.id,
    )
    db_session.add(workspace)
    if commit:
        await db_session.commit()
    else:
        await db_session.flush()
    return user, workspace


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
    user, workspace = await _create_test_workspace(db_session, commit=True)
    workspace_id = workspace.id
    user_id = user.id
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
    _, workspace = await _create_test_workspace(db_session)
    workspace_id = workspace.id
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
    first_report = obs_data["latest"]
    assert first_report is not None
    assert first_report["is_resolved"] is False
    assert "summary_prod" in first_report
    assert "summary_observe" in first_report
    assert "summary_dev" in first_report

    obs_run_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/observer/run",
        json={"trigger_source": "manual_ui"},
        headers=owner_headers,
    )
    assert obs_run_res.status_code == 201
    run_report = obs_run_res.json()
    assert run_report["trigger_source"] == "manual_ui"
    assert run_report["is_resolved"] is False
    assert isinstance(run_report["priorities"], list)

    # Verifica que a execução anterior foi automaticamente marcada como resolvida ao rodar a nova observação
    obs_list_after = await client.get(
        f"/api/v1/workspaces/{workspace_id}/observer/reports",
        headers=owner_headers,
    )
    assert obs_list_after.status_code == 200
    after_items = obs_list_after.json()["items"]
    prev_item = next(r for r in after_items if r["id"] == first_report["id"])
    assert prev_item["is_resolved"] is True
    assert prev_item["resolved_at"] is not None

    # 7. Marca manualmente a execução atual como resolvida via endpoint dedicado
    resolve_res = await client.post(
        f"/api/v1/workspaces/{workspace_id}/observer/reports/{run_report['id']}/resolve",
        headers=owner_headers,
    )
    assert resolve_res.status_code == 200
    resolved_report = resolve_res.json()
    assert resolved_report["is_resolved"] is True
    assert resolved_report["resolved_at"] is not None


@pytest.mark.asyncio
async def test_observer_ignores_synthetic_health_slow_and_groups_distinct_routes(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Garante que probes sintéticos SLOW_REQUEST em /health sejam ignorados pelo Observador
    e que múltiplos SLOW_REQUEST em rotas distintas detalhem suas próprias rotas e slices.
    """
    assert _infer_slice_from_path("/health") == "core"
    assert _infer_slice_from_path("/api/v1/auth/refresh") == "auth"
    assert _infer_slice_from_path("/api/v1/workspaces/5983cf75-c21c-439d-838d-6624ab57a95a/pessoas/list") == "pessoas"
    assert (
        _infer_slice_from_path(
            "/api/v1/workspaces/5983cf75-c21c-439d-838d-6624ab57a95a/storage/files/47e00176-3ef1-4de9-a9e2-7e00ca8fd510/spreadsheet"
        )
        == "storage"
    )
    assert (
        _infer_slice_from_path("/api/v1/workspaces/5983cf75-c21c-439d-838d-6624ab57a95a/observer/reports")
        == "audit"
    )

    async def _fake_bridge_rpc(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {
            "ok": True,
            "prod_containers": [
                {"name": "softforge-prod-api", "state": "running", "status": "Up (healthy)", "healthy": True},
            ],
            "dev_containers": [
                {"name": "softforge-dev-api", "state": "running", "status": "Up", "healthy": True},
            ],
            "worker_queue": {"container": "softforge-prod-worker", "j_complete": 5, "j_failed": 0, "j_retried": 0},
            "dev_worker_queue": {"container": "softforge-dev-worker", "j_complete": 2, "j_failed": 0, "j_retried": 0},
            "prod_api_errors_24h": 0,
            "prod_incidents_stats": {
                "total_all": 3,
                "total_24h": 3,
                "errors_500_24h": 0,
                "slow_24h": 3,
            },
            "prod_recent_incidents": [
                {
                    "id": str(uuid.uuid4()),
                    "incident_id": "INC-20261110-D82E",
                    "incident_type": "SLOW_REQUEST",
                    "status_code": 200,
                    "duration_ms": 1094.47,
                    "method": "GET",
                    "path": "/health",
                    "flight_logs": [],
                },
                {
                    "id": str(uuid.uuid4()),
                    "incident_id": "INC-20261110-B2A6",
                    "incident_type": "SLOW_REQUEST",
                    "status_code": 200,
                    "duration_ms": 1022.01,
                    "method": "GET",
                    "path": "/api/v1/workspaces/5983cf75-c21c-439d-838d-6624ab57a95a/pessoas/list",
                    "flight_logs": [],
                },
                {
                    "id": str(uuid.uuid4()),
                    "incident_id": "INC-20261110-BE19",
                    "incident_type": "SLOW_REQUEST",
                    "status_code": 200,
                    "duration_ms": 1015.34,
                    "method": "GET",
                    "path": "/api/v1/workspaces/5983cf75-c21c-439d-838d-6624ab57a95a/storage/files/47e00176-3ef1-4de9-a9e2-7e00ca8fd510/spreadsheet",
                    "flight_logs": [],
                },
            ],
            "guardrails": {"passed": True, "summary": "100% conforme"},
        }

    monkeypatch.setattr("src.slices.audit.service._bridge_rpc", _fake_bridge_rpc)

    _, workspace = await _create_test_workspace(db_session)
    report = await run_observer_scan(
        session=db_session,
        workspace_id=workspace.id,
        trigger_source="cli_skill",
    )

    assert report.incidents_slow_24h == 2
    assert report.incidents_total_24h == 2
    assert "INC-20261110-D82E" not in report.summary_observe
    assert "INC-20261110-B2A6" in report.summary_observe
    assert "INC-20261110-BE19" in report.summary_observe

    slow_prio = next((p for p in report.priorities if p["id"] == "prod-slow-requests"), None)
    assert slow_prio is not None
    assert slow_prio["suggested_slice"] == "pessoas"
    assert "pessoas, storage" in slow_prio["title"]
    assert "INC-20261110-D82E" not in slow_prio["incident_ids"]
    assert "/pessoas/list" in slow_prio["description"]
    assert "/spreadsheet" in slow_prio["description"]


@pytest.mark.asyncio
async def test_incident_id_entropy_idempotency_and_log_secret_redaction(
    db_session: AsyncSession,
) -> None:
    """Garante formato INC-YYYYMMDD-XXXXXXXX (8 hex), inserção idempotente e redação de ?token=/apikey=."""
    from src.core.flight_recorder import generate_incident_id
    from src.core.logging import redact_url_query_secrets
    from src.slices.audit.service import create_system_incident

    inc_code = generate_incident_id()
    parts = inc_code.split("-")
    assert len(parts) == 3
    assert parts[0] == "INC"
    assert len(parts[1]) == 8
    assert len(parts[2]) == 8

    # 1ª gravação e retry idempotente com o mesmo request_id (não lança UniqueViolationError)
    first = await create_system_incident(
        session=db_session,
        incident_id=inc_code,
        incident_type="SLOW_REQUEST",
        status_code=200,
        duration_ms=1450.5,
        method="GET",
        path="/api/v1/test",
        flight_logs=[],
        request_id="req-same-123",
    )
    retry_same = await create_system_incident(
        session=db_session,
        incident_id=inc_code,
        incident_type="SLOW_REQUEST",
        status_code=200,
        duration_ms=1450.5,
        method="GET",
        path="/api/v1/test",
        flight_logs=[],
        request_id="req-same-123",
    )
    assert retry_same.id == first.id

    # Caso raro de colisão com request_id distinto -> regenera incident_id automaticamente sem falhar
    collided = await create_system_incident(
        session=db_session,
        incident_id=inc_code,
        incident_type="SLOW_REQUEST",
        status_code=404,
        duration_ms=1200.0,
        method="GET",
        path="/api/v1/other",
        flight_logs=[],
        request_id="req-different-999",
    )
    assert collided.id != first.id
    assert collided.incident_id != inc_code

    raw_log = (
        '172.20.0.1:0 - "GET /api/v1/whatsapp/media/id/foto.jpg'
        '?token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.segredo&apikey=wpp_live_abc123 HTTP/1.1" 200'
    )
    redacted = redact_url_query_secrets(raw_log)
    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in redacted
    assert "wpp_live_abc123" not in redacted
    assert "token=[REDACTED]" in redacted
    assert "apikey=[REDACTED]" in redacted



