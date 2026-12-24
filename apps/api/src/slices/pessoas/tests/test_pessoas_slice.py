import uuid

import pytest
from httpx import AsyncClient

from src.slices.pessoas.service import infer_person_type, normalize_digits


def test_pessoas_document_normalization_and_person_type_inference() -> None:
    assert normalize_digits("123.456.789-01") == "12345678901"
    assert normalize_digits("12.345.678/0001-99") == "12345678000199"
    assert infer_person_type("123.456.789-01") == "PF"
    assert infer_person_type("12.345.678/0001-99") == "PJ"
    assert infer_person_type("", "PJ") == "PJ"
    assert infer_person_type(None, None) == "ND"


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"pessoas_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Pessoas Tester"},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Pessoas"},
        headers=headers,
    )
    assert ws.status_code == 201
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_pessoas_bootstrap_crud_and_groups_endpoints(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Bootstrap (seeds default groups + syncs workspace Owner as PessoasPerson with is_user=True)
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/bootstrap?trashed=false",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot_data = boot_resp.json()
    assert len(boot_data["groups"]) >= 2
    assert boot_data["kpis"]["total_active"] == 1
    assert boot_data["kpis"]["users_count"] == 1
    owner_person = boot_data["persons"][0]
    assert owner_person["is_user"] is True
    assert owner_person["workspace_role"] == "owner"

    # Proteção do Proprietário (Owner): não pode enviar para lixeira nem bloquear
    owner_trash_attempt = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person['id']}?permanent=false",
        headers=headers,
    )
    assert owner_trash_attempt.status_code == 400

    owner_block_attempt = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person['id']}",
        headers=headers,
        json={"status": "blocked"},
    )
    assert owner_block_attempt.status_code == 400

    # 2. Create PF Person (Cliente)
    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "Maria Oliveira",
            "person_type": "PF",
            "doc_num": "123.456.789-01",
            "ct_main_email": "maria@exemplo.com.br",
            "ct_mobile_phone": "11999998888",
            "addr_city": "São Paulo",
            "addr_state": "SP",
            "is_customer": True,
        },
    )
    assert create_resp.status_code == 200
    person = create_resp.json()
    person_id = person["id"]
    assert person["name"] == "MARIA OLIVEIRA"
    assert person["person_type"] == "PF"
    assert person["is_customer"] is True

    # 3. List by role=customer
    list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?role=customer",
        headers=headers,
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    # 4. Soft-delete (Trash) & Restore
    trash_resp = await client.delete(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}?permanent=false",
        headers=headers,
    )
    assert trash_resp.status_code == 200

    restore_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}/restore",
        headers=headers,
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["is_trashed"] is False

    # 5. Public Self-Registration (Auto-Cadastro 24h + Single-Use)
    invite_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/invites",
        headers=headers,
        json={"default_role": "customer"},
    )
    assert invite_resp.status_code == 200
    invite_data = invite_resp.json()
    invite_token = invite_data["token"]
    assert invite_data["registration_path"] == f"/c/{invite_token}"

    # Public GET without auth header
    pub_info_resp = await client.get(f"/api/v1/pessoas/auto-cadastro/{invite_token}")
    assert pub_info_resp.status_code == 200
    pub_info = pub_info_resp.json()
    assert pub_info["workspace_name"] == "Workspace Pessoas"
    assert pub_info["default_role"] == "customer"

    # Public POST without auth header
    pub_submit_resp = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{invite_token}",
        json={
            "name": "Carlos Auto Cadastro",
            "doc_num": "987.654.321-00",
            "person_type": "PF",
            "ct_main_email": "carlos@autocadastro.com.br",
            "ct_mobile_phone": "(31) 98888-7777",
            "addr_postcode": "30140-071",
            "addr_city": "Belo Horizonte",
            "addr_state": "MG",
        },
    )
    assert pub_submit_resp.status_code == 200
    pub_submit = pub_submit_resp.json()
    assert pub_submit["status"] == "registered"
    assert pub_submit["name"] == "CARLOS AUTO CADASTRO"

    # Single-use: subsequent GET or POST with same token returns 410 Gone
    pub_second_resp = await client.get(f"/api/v1/pessoas/auto-cadastro/{invite_token}")
    assert pub_second_resp.status_code == 410


@pytest.mark.asyncio
async def test_get_person_by_id_tenant_isolation_and_contact_sync(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)
    other_ws_id, other_headers = await _setup_workspace(client)

    # 1. Criar Pessoa no workspace 1
    create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "EMPRESA ALFA LTDA",
            "profile_name": "Alfa Comercial",
            "person_type": "PJ",
            "doc_num": "11.222.333/0001-81",
            "ct_main_email": "contato@alfa.com.br",
            "is_customer": True,
        },
    )
    assert create_resp.status_code == 200
    person_id = create_resp.json()["id"]

    # 2. GET /pessoas/items/{person_id} retorna 200 com todos os campos serializados
    get_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=headers,
    )
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == person_id
    assert data["name"] == "EMPRESA ALFA LTDA"
    assert data["profile_name"] == "ALFA COMERCIAL"
    assert data["is_customer"] is True

    # 3. Isolamento multi-tenant e UUID inexistente
    cross_access_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
        headers=other_headers,
    )
    assert cross_access_resp.status_code == 403

    cross_ws_resp = await client.get(
        f"/api/v1/workspaces/{other_ws_id}/pessoas/items/{person_id}",
        headers=other_headers,
    )
    assert cross_ws_resp.status_code == 404

    missing_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{uuid.uuid4()}",
        headers=headers,
    )
    assert missing_resp.status_code == 404

    # 4. Vincula a um contato do Conversa (se a fatia estiver instalada) e valida sync bidirecional no PUT
    inbound_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
        headers=headers,
        json={
            "channel": "whatsapp",
            "wa_identity": "5511988887777@s.whatsapp.net",
            "phone": "5511988887777",
            "profile_name": "Alfa Zap",
            "body": "Olá!",
            "external_id": f"IN_SYNC_{uuid.uuid4().hex[:6]}",
        },
    )
    if inbound_resp.status_code in (200, 201):
        contacts_resp = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
            headers=headers,
        )
        assert contacts_resp.status_code == 200
        contact_id = contacts_resp.json()[0]["id"]

        link_resp = await client.patch(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
            headers=headers,
            json={"person_id": person_id},
        )
        assert link_resp.status_code == 200

        upd_resp = await client.put(
            f"/api/v1/workspaces/{workspace_id}/pessoas/items/{person_id}",
            headers=headers,
            json={
                "name": "EMPRESA ALFA S.A.",
                "profile_name": "Alfa Atendimento",
            },
        )
        assert upd_resp.status_code == 200

        contact_after = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{contact_id}",
            headers=headers,
        )
        assert contact_after.status_code == 200
        assert contact_after.json()["name"] == "ALFA ATENDIMENTO"
        assert contact_after.json()["person_name"] == "EMPRESA ALFA S.A."


@pytest.mark.asyncio
async def test_pessoas_my_address_self_service_rbac_and_tenant_isolation(
    client: AsyncClient,
) -> None:
    workspace_id, owner_headers = await _setup_workspace(client)
    other_ws_id, _ = await _setup_workspace(client)

    # 1. Owner consulta /me/address (auto-vínculo garante Pessoa) e atualiza endereço
    my_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=owner_headers,
    )
    assert my_get.status_code == 200, my_get.text
    my_data = my_get.json()
    assert my_data["can_open_in_pessoas"] is True
    owner_person_id = my_data["person_id"]

    my_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=owner_headers,
        json={
            "addr_postcode": "30140-071",
            "addr_street": "Av. Brasil",
            "addr_number": "1000",
            "addr_complement": "Sala 402",
            "addr_neighborhood": "Funcionários",
            "addr_city": "Belo Horizonte",
            "addr_state": "mg",
            "addr_ibge_code": "3106200",
        },
    )
    assert my_patch.status_code == 200, my_patch.text
    patched = my_patch.json()
    assert patched["addr_postcode"] == "30140-071"
    assert patched["addr_street"] == "AV. BRASIL"
    assert patched["addr_state"] == "MG"
    assert patched["addr_ibge_code"] == "3106200"

    # Confirma que o mesmo registro PessoasPerson em /pessoas/items/{id} recebeu o endereço
    item_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{owner_person_id}",
        headers=owner_headers,
    )
    assert item_res.status_code == 200
    assert item_res.json()["addr_street"] == "AV. BRASIL"
    assert item_res.json()["addr_city"] == "BELO HORIZONTE"
    assert item_res.json()["addr_state"] == "MG"

    # 2. Adiciona membro VIEWER: bloqueado em PUT /pessoas/items/{id}, liberado em /me/address
    viewer_email = f"viewer_{uuid.uuid4().hex[:8]}@softforge.dev"
    add_mem = await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        headers=owner_headers,
        json={
            "email": viewer_email,
            "role": "viewer",
            "person_name": "Viewer Self Service",
            "initial_password": "ViewerPassword123!",
        },
    )
    assert add_mem.status_code in (200, 201), add_mem.text

    viewer_login = await client.post(
        "/api/v1/auth/login",
        json={"email": viewer_email, "password": "ViewerPassword123!"},
    )
    assert viewer_login.status_code == 200
    viewer_headers = {"Authorization": f"Bearer {viewer_login.json()['access_token']}"}

    v_get = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_get.status_code == 200
    viewer_person_id = v_get.json()["person_id"]
    assert viewer_person_id != owner_person_id
    assert v_get.json()["can_open_in_pessoas"] is True

    forbidden_put = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{viewer_person_id}",
        headers=viewer_headers,
        json={"addr_city": "Tentativa Indevida"},
    )
    assert forbidden_put.status_code == 403

    v_patch = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
        json={
            "addr_postcode": "01310-100",
            "addr_street": "Av. Paulista",
            "addr_number": "1578",
            "addr_city": "São Paulo",
            "addr_state": "SP",
        },
    )
    assert v_patch.status_code == 200
    assert v_patch.json()["addr_city"] == "SÃO PAULO"

    # 3. can_open_in_pessoas reflete permissão de leitura e ativação de pessoas_todas
    disable_slice = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/pessoas_todas/settings",
        headers=owner_headers,
        json={"is_enabled": False},
    )
    assert disable_slice.status_code == 200
    v_disabled = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_disabled.status_code == 200
    assert v_disabled.json()["can_open_in_pessoas"] is False

    hide_viewer_view = await client.put(
        f"/api/v1/workspaces/{workspace_id}/slices/pessoas_todas/settings",
        headers=owner_headers,
        json={
            "is_enabled": True,
            "role_permissions": {
                "viewer": {
                    "view": False,
                    "create": False,
                    "edit": False,
                    "delete": False,
                    "manage": False,
                }
            },
        },
    )
    assert hide_viewer_view.status_code == 200
    v_hidden = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/me/address",
        headers=viewer_headers,
    )
    assert v_hidden.json()["can_open_in_pessoas"] is False

    # 4. Isolamento multi-tenant: owner adiciona workspace B com o mesmo usuário
    ws_b = await client.post(
        "/api/v1/workspaces",
        json={"name": "Workspace Secundário B"},
        headers=owner_headers,
    )
    assert ws_b.status_code == 201
    ws_b_id = ws_b.json()["id"]
    b_get = await client.get(
        f"/api/v1/workspaces/{ws_b_id}/pessoas/me/address",
        headers=owner_headers,
    )
    assert b_get.status_code == 200
    assert b_get.json()["person_id"] != owner_person_id
    assert b_get.json()["addr_street"] is None
    assert other_ws_id != ws_b_id


@pytest.mark.asyncio
async def test_pessoas_slug_generation_rename_and_lookup_by_slug_or_uuid(
    client: AsyncClient,
) -> None:
    """Valida geração única de slug, lookup via UUID ou slug em GET /items/{ref} e rename."""
    workspace_id, headers = await _setup_workspace(client)

    p1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "João da Silva Serviços", "person_type": "PF"},
        headers=headers,
    )
    assert p1_resp.status_code == 200
    p1 = p1_resp.json()
    assert p1["slug"] == "joao-da-silva-servicos"

    p2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        json={"name": "João da Silva Serviços", "person_type": "PF"},
        headers=headers,
    )
    assert p2_resp.status_code == 200
    assert p2_resp.json()["slug"] == "joao-da-silva-servicos-2"

    by_slug = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['slug']}",
        headers=headers,
    )
    assert by_slug.status_code == 200
    assert by_slug.json()["id"] == p1["id"]
    assert by_slug.json()["slug"] == "joao-da-silva-servicos"

    by_uuid = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['id']}",
        headers=headers,
    )
    assert by_uuid.status_code == 200
    assert by_uuid.json()["slug"] == "joao-da-silva-servicos"

    renamed = await client.put(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p1['id']}",
        json={"name": "Maria Clara Tecnologia"},
        headers=headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["slug"] == "maria-clara-tecnologia"

    old_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/joao-da-silva-servicos",
        headers=headers,
    )
    assert old_res.status_code == 404

    new_res = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/maria-clara-tecnologia",
        headers=headers,
    )
    assert new_res.status_code == 200
    assert new_res.json()["id"] == p1["id"]


@pytest.mark.asyncio
async def test_pessoas_uppercase_names_filiation_accents_and_mirror_isolation(
    client: AsyncClient,
) -> None:
    """Valida CAIXA ALTA em 100% das Pessoas (PF/PJ/papéis), espelhos vinculados e preservação de User/contatos avulsos."""
    workspace_id, headers = await _setup_workspace(client)

    # 1. User.full_name permanece original enquanto sua Pessoa sincronizada no workspace fica em CAIXA ALTA
    me_resp = await client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["full_name"] == "Pessoas Tester"

    list_me_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list",
        headers=headers,
    )
    assert list_me_resp.status_code == 200
    owner_person = next(p for p in list_me_resp.json() if p["is_user"])
    assert owner_person["name"] == "PESSOAS TESTER"
    assert owner_person["profile_name"] == "PESSOAS TESTER"

    # 2. PF (fornecedor) com acentos PT-BR e filiação -> tudo em CAIXA ALTA preservando acentos e slug minúsculo
    pf_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "  joão   da conceição ",
            "profile_name": " joão conceição ",
            "mother_name": " maria de nazaré ",
            "father_name": " josé antônio ",
            "person_type": "PF",
            "doc_num": "52998224725",
            "is_supplier": True,
        },
    )
    assert pf_resp.status_code == 200
    pf_data = pf_resp.json()
    assert pf_data["name"] == "JOÃO DA CONCEIÇÃO"
    assert pf_data["profile_name"] == "JOÃO CONCEIÇÃO"
    assert pf_data["mother_name"] == "MARIA DE NAZARÉ"
    assert pf_data["father_name"] == "JOSÉ ANTÔNIO"
    assert pf_data["slug"] == "joao-da-conceicao"

    # Espelho FinancasParty vinculado recebe name/trade_name em CAIXA ALTA
    parties_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/parties",
        headers=headers,
    )
    if parties_resp.status_code == 200:
        party = next(pt for pt in parties_resp.json() if pt["id"] == pf_data["financas_party_id"])
        assert party["name"] == "JOÃO DA CONCEIÇÃO"
        assert party["trade_name"] == "JOÃO CONCEIÇÃO"

    # 3. Contato WhatsApp avulso (não vinculado) NÃO deve ter o nome alterado
    for phone_val, prof in (("5511977770001", "Contato Vinculado WA"), ("5511977770002", "Contato Avulso Zap")):
        inb = await client.post(
            f"/api/v1/workspaces/{workspace_id}/conversa/inbound",
            headers=headers,
            json={
                "channel": "whatsapp",
                "wa_identity": f"{phone_val}@s.whatsapp.net",
                "phone": phone_val,
                "profile_name": prof,
                "body": "Olá",
                "external_id": f"UPP_{uuid.uuid4().hex[:6]}",
            },
        )
        assert inb.status_code in (200, 201)

    contacts_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts",
        headers=headers,
    )
    if contacts_resp.status_code == 200:
        by_phone = {c["phone"]: c for c in contacts_resp.json()}
        linked_cid = by_phone["5511977770001"]["id"]
        unlinked_cid = by_phone["5511977770002"]["id"]

        # Cadastro rápido via CRM normaliza Pessoa e contato vinculado 1:1
        quick_resp = await client.patch(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{linked_cid}",
            headers=headers,
            json={
                "name": "Contato Vinculado WA",
                "create_person": {
                    "name": "água & café ltda",
                    "person_type": "PJ",
                    "doc_num": "11.222.333/0001-81",
                    "email": "contato@aguacafe.com.br",
                },
            },
        )
        assert quick_resp.status_code == 200
        q_json = quick_resp.json()
        assert q_json["person_name"] == "ÁGUA & CAFÉ LTDA"
        assert q_json["name"] == "CONTATO VINCULADO WA"

        unlinked_get = await client.get(
            f"/api/v1/workspaces/{workspace_id}/conversa/contacts/{unlinked_cid}",
            headers=headers,
        )
        assert unlinked_get.status_code == 200
        assert unlinked_get.json()["name"] == "Contato Avulso Zap"

    # 4. Auto-cadastro público com papel não-contato (employee) também normaliza tudo em CAIXA ALTA
    inv_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/invites",
        headers=headers,
        json={"roles": ["employee"]},
    )
    assert inv_resp.status_code == 200
    tok = inv_resp.json()["token"]
    pub_resp = await client.post(
        f"/api/v1/pessoas/auto-cadastro/{tok}",
        json={
            "name": "luís sérgio macedo",
            "profile_name": "luís macedo",
            "mother_name": "francisca inês",
            "father_name": "antônio carlos",
            "doc_num": "11144477735",
            "person_type": "PF",
            "ct_main_email": "luis.macedo@exemplo.com.br",
        },
    )
    assert pub_resp.status_code == 200
    created_emp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{pub_resp.json()['person_id']}",
        headers=headers,
    )
    assert created_emp.status_code == 200
    emp_json = created_emp.json()
    assert emp_json["name"] == "LUÍS SÉRGIO MACEDO"
    assert emp_json["profile_name"] == "LUÍS MACEDO"
    assert emp_json["mother_name"] == "FRANCISCA INÊS"
    assert emp_json["father_name"] == "ANTÔNIO CARLOS"


def test_migration_0084_uppercase_pessoas_names_retroactive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida que a migração 0084 normaliza retroativamente pessoas, espelhos vinculados e preserva users/contatos avulsos."""
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa

    mig_path = (
        Path(__file__).resolve().parents[4]
        / "alembic"
        / "versions"
        / "0084_uppercase_pessoas_names.py"
    )
    spec = importlib.util.spec_from_file_location("mig_0084", mig_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE users (id TEXT PRIMARY KEY, full_name TEXT)"))
        conn.execute(
            sa.text(
                "CREATE TABLE financas_parties (id TEXT PRIMARY KEY, name TEXT, trade_name TEXT)"
            )
        )
        conn.execute(
            sa.text(
                "CREATE TABLE conversa_contacts (id TEXT PRIMARY KEY, person_id TEXT, name TEXT)"
            )
        )
        conn.execute(
            sa.text(
                """
                CREATE TABLE pessoas_persons (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    profile_name TEXT,
                    mother_name TEXT,
                    father_name TEXT,
                    financas_party_id TEXT,
                    whatsapp_contact_id TEXT
                )
                """
            )
        )
        conn.execute(sa.text("INSERT INTO users VALUES ('u1', 'Maurício de Lima')"))
        conn.execute(
            sa.text(
                "INSERT INTO financas_parties VALUES ('fp1', 'água & café', 'Café Central'), ('fp_orphan', 'Fornecedor Avulso', 'Avulso')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO conversa_contacts VALUES ('c1', 'p1', 'João Zap'), ('c2', NULL, 'Contato ViaFk'), ('c_unlinked', NULL, 'Amigo WhatsApp')"
            )
        )
        conn.execute(
            sa.text(
                """
                INSERT INTO pessoas_persons VALUES
                    ('p1', '  joão   da conceição ', 'joão conceição', 'maria de nazaré', 'josé antônio', 'fp1', 'c1'),
                    ('p2', 'empresa são josé', NULL, NULL, NULL, NULL, 'c2')
                """
            )
        )

        class _DummyCtx:
            as_sql = False

        monkeypatch.setattr(mod.op, "get_bind", lambda: conn)
        monkeypatch.setattr(mod.op, "get_context", lambda: _DummyCtx())

        mod.upgrade()

        p_rows = {
            r[0]: r[1:]
            for r in conn.execute(
                sa.text(
                    "SELECT id, name, profile_name, mother_name, father_name FROM pessoas_persons"
                )
            ).fetchall()
        }
        assert p_rows["p1"] == (
            "JOÃO DA CONCEIÇÃO",
            "JOÃO CONCEIÇÃO",
            "MARIA DE NAZARÉ",
            "JOSÉ ANTÔNIO",
        )
        assert p_rows["p2"] == ("EMPRESA SÃO JOSÉ", None, None, None)

        fp_rows = {
            r[0]: r[1:]
            for r in conn.execute(
                sa.text("SELECT id, name, trade_name FROM financas_parties")
            ).fetchall()
        }
        assert fp_rows["fp1"] == ("JOÃO DA CONCEIÇÃO", "JOÃO CONCEIÇÃO")
        assert fp_rows["fp_orphan"] == ("Fornecedor Avulso", "Avulso")

        cc_rows = {
            r[0]: r[1]
            for r in conn.execute(sa.text("SELECT id, name FROM conversa_contacts")).fetchall()
        }
        assert cc_rows["c1"] == "JOÃO CONCEIÇÃO"
        assert cc_rows["c2"] == "EMPRESA SÃO JOSÉ"
        assert cc_rows["c_unlinked"] == "Amigo WhatsApp"

        u_name = conn.execute(sa.text("SELECT full_name FROM users WHERE id = 'u1'")).scalar()
        assert u_name == "Maurício de Lima"


@pytest.mark.asyncio
async def test_pessoas_tw6_n2h_full_uppercase_exceptions_and_unaccent_cross_search(
    client: AsyncClient,
) -> None:
    """Valida escrita de imprensa em 100% dos campos de Pessoas/Grupos/Contas, exceções e busca sem acento/cedilha."""
    workspace_id, headers = await _setup_workspace(client)

    # 1. Criação de Pessoa com todos os campos em minúscula/misto + exceções preservadas
    p_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "  joão   da conceição ",
            "profile_name": " joão conceição ",
            "mother_name": " maria de nazaré ",
            "father_name": " josé antônio ",
            "place_of_birth": " são luís ",
            "pf_rg": " 2498332 pc-pa ",
            "pj_cnae": " comércio varejista de peças ",
            "pj_state_number": " isento ",
            "pj_city_number": " im-9988 ",
            "addr_street": " av. getúlio vargas ",
            "addr_number": " s/n ",
            "addr_complement": " galpão coração ",
            "addr_neighborhood": " centro histórico ",
            "addr_city": " açailândia ",
            "addr_state": " ma ",
            "ct_main_email": "  Joao.Conceicao@Exemplo.COM.br ",
            "ct_website_url": "https://Exemplo.com/JoaoPerfil",
            "notes": "Observação livre com Minúsculas e Acentos.",
            "is_customer": True,
            "is_supplier": True,
        },
    )
    assert p_resp.status_code == 200, p_resp.text
    p = p_resp.json()
    assert p["name"] == "JOÃO DA CONCEIÇÃO"
    assert p["profile_name"] == "JOÃO CONCEIÇÃO"
    assert p["mother_name"] == "MARIA DE NAZARÉ"
    assert p["father_name"] == "JOSÉ ANTÔNIO"
    assert p["place_of_birth"] == "SÃO LUÍS"
    assert p["pf_rg"] == "2498332 PC-PA"
    assert p["pj_cnae"] == "COMÉRCIO VAREJISTA DE PEÇAS"
    assert p["pj_state_number"] == "ISENTO"
    assert p["pj_city_number"] == "IM-9988"
    assert p["addr_street"] == "AV. GETÚLIO VARGAS"
    assert p["addr_number"] == "S/N"
    assert p["addr_complement"] == "GALPÃO CORAÇÃO"
    assert p["addr_neighborhood"] == "CENTRO HISTÓRICO"
    assert p["addr_city"] == "AÇAILÂNDIA"
    assert p["addr_state"] == "MA"
    # Exceções preservadas
    assert p["ct_main_email"] == "joao.conceicao@exemplo.com.br"
    assert p["ct_website_url"] == "https://Exemplo.com/JoaoPerfil"
    assert p["notes"] == "Observação livre com Minúsculas e Acentos."
    assert p["slug"] == "joao-da-conceicao"

    # 2. Grupo normalizado em CAIXA ALTA (name e description) + busca sem acento/cedilha
    g_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/groups",
        headers=headers,
        json={
            "name": "  equipe de manutenção elétrica ",
            "description": " técnicos de proteção e medição ",
        },
    )
    assert g_resp.status_code == 200, g_resp.text
    g = g_resp.json()
    assert g["name"] == "EQUIPE DE MANUTENÇÃO ELÉTRICA"
    assert g["description"] == "TÉCNICOS DE PROTEÇÃO E MEDIÇÃO"

    g_search = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/groups?q=manutencao",
        headers=headers,
    )
    assert g_search.status_code == 200
    assert [row["id"] for row in g_search.json()] == [g["id"]]

    # 3. Conta financeira normaliza label/bank_name/holder_name e preserva pix_key e notes
    fa_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items/{p['id']}/financial-accounts",
        headers=headers,
        json={
            "label": "  conta coração itaú ",
            "pix_key_type": "email",
            "pix_key": "Pix.Chave@Exemplo.Com",
            "bank_name": " itaú unibanco ",
            "account_number": "12345-6",
            "holder_name": " joão da conceição ",
            "notes": "Enviar comprovante no WhatsApp.",
        },
    )
    assert fa_resp.status_code == 200, fa_resp.text
    fa = fa_resp.json()
    assert fa["label"] == "CONTA CORAÇÃO ITAÚ"
    assert fa["bank_name"] == "ITAÚ UNIBANCO"
    assert fa["holder_name"] == "JOÃO DA CONCEIÇÃO"
    assert fa["pix_key"] == "Pix.Chave@Exemplo.Com"
    assert fa["notes"] == "Enviar comprovante no WhatsApp."

    # 4. Buscas bidirecionais sem acento/cedilha em Pessoas, Finanças e Conversa
    pes_no_accent = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?q=conceicao",
        headers=headers,
    )
    assert pes_no_accent.status_code == 200
    assert [row["id"] for row in pes_no_accent.json()] == [p["id"]]

    pes_city_no_accent = await client.get(
        f"/api/v1/workspaces/{workspace_id}/pessoas/list?q=acailandia",
        headers=headers,
    )
    assert pes_city_no_accent.status_code == 200
    assert [row["id"] for row in pes_city_no_accent.json()] == [p["id"]]

    fin_parties = await client.get(
        f"/api/v1/workspaces/{workspace_id}/financas/parties?q=conceicao",
        headers=headers,
    )
    if fin_parties.status_code == 200:
        assert any(pt["name"] == "JOÃO DA CONCEIÇÃO" for pt in fin_parties.json())

    conv_lookup = await client.get(
        f"/api/v1/workspaces/{workspace_id}/conversa/contacts/person-lookup?q=conceicao",
        headers=headers,
    )
    if conv_lookup.status_code == 200:
        assert [row["id"] for row in conv_lookup.json()] == [p["id"]]


def test_migration_0117_unaccent_and_uppercase_pessoas_retroactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valida que a migração 0117 normaliza Pessoas, Grupos, Contas Financeiras e espelhos preservando exceções."""
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa

    mig_path = (
        Path(__file__).resolve().parents[4]
        / "alembic"
        / "versions"
        / "0117_unaccent_and_uppercase_pessoas.py"
    )
    spec = importlib.util.spec_from_file_location("mig_0117", mig_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                """
                CREATE TABLE pessoas_persons (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    slug TEXT NOT NULL,
                    profile_name TEXT,
                    mother_name TEXT,
                    father_name TEXT,
                    place_of_birth TEXT,
                    pj_cnae TEXT,
                    pf_rg TEXT,
                    pj_state_number TEXT,
                    pj_city_number TEXT,
                    addr_street TEXT,
                    addr_number TEXT,
                    addr_complement TEXT,
                    addr_neighborhood TEXT,
                    addr_city TEXT,
                    addr_state TEXT,
                    ct_main_email TEXT,
                    ct_website_url TEXT,
                    notes TEXT,
                    financas_party_id TEXT,
                    whatsapp_contact_id TEXT,
                    is_trashed INTEGER DEFAULT 0
                )
                """
            )
        )
        conn.execute(
            sa.text(
                "CREATE TABLE pessoas_groups (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT)"
            )
        )
        conn.execute(
            sa.text(
                """
                CREATE TABLE pessoas_financial_accounts (
                    id TEXT PRIMARY KEY,
                    label TEXT,
                    bank_name TEXT,
                    holder_name TEXT,
                    pix_key TEXT,
                    notes TEXT
                )
                """
            )
        )
        conn.execute(
            sa.text(
                "CREATE TABLE financas_parties (id TEXT PRIMARY KEY, name TEXT, trade_name TEXT, city TEXT, uf TEXT)"
            )
        )
        conn.execute(
            sa.text(
                "CREATE TABLE conversa_contacts (id TEXT PRIMARY KEY, person_id TEXT, name TEXT)"
            )
        )

        conn.execute(
            sa.text(
                """
                INSERT INTO pessoas_persons VALUES (
                    'p1', '  joão  conceição ', 'joao-conceicao', 'joão', 'maria nazaré', 'josé',
                    'são luís', 'serviços de ti', '12345 ssp-ma', 'isento', 'im-1',
                    'rua das flores', '10a', 'sala coração', 'centro', 'açailândia', 'ma',
                    '  Joao@Exemplo.Com ', 'https://Site.com/Case', 'Nota livre',
                    'fp1', 'c1', 0
                )
                """
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO pessoas_groups VALUES ('g1', '  equipe técnica ', ' manutenção geral ')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO pessoas_financial_accounts VALUES ('fa1', ' pix principal ', ' itaú ', ' joão conceição ', 'ChavePix@Exemplo.Com', 'Nota PIX livre')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO financas_parties VALUES ('fp1', 'joão', 'joão', 'açailândia', 'ma'), ('fp_orphan', 'Avulso Ltda', 'Avulso', 'Curitiba', 'pr')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO conversa_contacts VALUES ('c1', 'p1', 'João Zap'), ('c_orphan', NULL, 'Contato Livre')"
            )
        )

        class _DummyCtx:
            as_sql = False

        monkeypatch.setattr(mod.op, "get_bind", lambda: conn)
        monkeypatch.setattr(mod.op, "get_context", lambda: _DummyCtx())

        mod.upgrade()

        p_row = conn.execute(
            sa.text(
                "SELECT name, slug, addr_street, addr_city, addr_state, ct_main_email, ct_website_url, notes FROM pessoas_persons WHERE id='p1'"
            )
        ).fetchone()
        assert p_row == (
            "JOÃO CONCEIÇÃO",
            "joao-conceicao",
            "RUA DAS FLORES",
            "AÇAILÂNDIA",
            "MA",
            "joao@exemplo.com",
            "https://Site.com/Case",
            "Nota livre",
        )

        g_row = conn.execute(
            sa.text("SELECT name, description FROM pessoas_groups WHERE id='g1'")
        ).fetchone()
        assert g_row == ("EQUIPE TÉCNICA", "MANUTENÇÃO GERAL")

        fa_row = conn.execute(
            sa.text(
                "SELECT label, bank_name, holder_name, pix_key, notes FROM pessoas_financial_accounts WHERE id='fa1'"
            )
        ).fetchone()
        assert fa_row == (
            "PIX PRINCIPAL",
            "ITAÚ",
            "JOÃO CONCEIÇÃO",
            "ChavePix@Exemplo.Com",
            "Nota PIX livre",
        )

        fp_rows = {
            r[0]: r[1:]
            for r in conn.execute(
                sa.text("SELECT id, name, trade_name, city, uf FROM financas_parties")
            ).fetchall()
        }
        assert fp_rows["fp1"] == ("JOÃO CONCEIÇÃO", "JOÃO", "AÇAILÂNDIA", "MA")
        assert fp_rows["fp_orphan"] == ("Avulso Ltda", "Avulso", "Curitiba", "pr")

        cc_rows = {
            r[0]: r[1]
            for r in conn.execute(sa.text("SELECT id, name FROM conversa_contacts")).fetchall()
        }
        assert cc_rows["c1"] == "JOÃO"
        assert cc_rows["c_orphan"] == "Contato Livre"





