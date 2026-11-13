import uuid

import pytest
from httpx import AsyncClient


async def _setup_workspace(client: AsyncClient) -> tuple[str, dict[str, str]]:
    unique_email = f"suprimentos_{uuid.uuid4().hex[:8]}@softforge.dev"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "Password123!", "full_name": "Suprimentos Tester"},
    )
    assert reg.status_code in (200, 201)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": unique_email, "password": "Password123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post(
        "/api/v1/workspaces",
        json={"name": f"Workspace Suprimentos {uuid.uuid4().hex[:6]}"},
        headers=headers,
    )
    assert ws.status_code in (200, 201)
    return ws.json()["id"], headers


@pytest.mark.asyncio
async def test_suprimentos_bootstrap_and_atomic_operations_flow(client: AsyncClient) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Bootstrap seeds only Units, Departments, and Operation Types; Depots/Materials/Services start empty
    boot_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_resp.status_code == 200
    boot = boot_resp.json()
    assert len(boot["units"]) >= 8
    assert len(boot["departments"]) >= 5
    assert len(boot["operation_types"]) >= 6
    assert len(boot["depots"]) == 0
    assert len(boot["materials"]) == 0
    assert len(boot["services"]) == 0

    # 2. Create P3 Depot and Serialized Material
    depot_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={"name": "Almoxarifado Central BH", "position_level": 3, "city": "Belo Horizonte", "state": "MG"},
    )
    assert depot_resp.status_code == 200
    depot_id = depot_resp.json()["id"]

    mat_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "ONU GPON Dual Band Wi-Fi 6",
            "code": "ONU-AX3000",
            "has_serial_number": True,
            "unit_cost": 185.0,
            "requester_codes": [{"requester_name": "Solicitante Principal", "code": "SAP-9988"}],
        },
    )
    assert mat_resp.status_code == 200
    mat_id = mat_resp.json()["id"]

    # 3. Register ENTRY operation with 2 serial numbers
    op_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/operations",
        headers=headers,
        json={
            "nature": "ENTRY",
            "target_depot_id": depot_id,
            "document_number": "NF-9001",
            "items": [
                {
                    "material_id": mat_id,
                    "quantity": 2,
                    "unit_cost": 185.0,
                    "serial_numbers": ["SN-ONU-001", "SN-ONU-002"],
                }
            ],
        },
    )
    assert op_resp.status_code == 200
    assert op_resp.json()["total_quantity"] == 2.0

    # 4. Verify balance and serials updated atomically
    boot2 = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert boot2["kpis"]["total_balance"] == 2.0
    assert boot2["kpis"]["serials_available_count"] == 2

    # 5. Inventory is strictly a physical count: starts counted_qty at 0 and NEVER alters depot balance
    inv_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories",
        headers=headers,
        json={"depot_id": depot_id, "notes": "Contagem física mensal"},
    )
    assert inv_resp.status_code == 200
    inv_data = inv_resp.json()
    inv_id = inv_data["id"]
    assert inv_data["status"] == "IN_PROGRESS"
    assert inv_data["items_snapshot"][0]["expected_qty"] == 2.0
    assert inv_data["items_snapshot"][0]["requester_qty"] == 0.0
    assert inv_data["items_snapshot"][0]["requester_code"] == "SAP-9988"
    assert inv_data["items_snapshot"][0]["counted_qty"] == 0.0
    assert inv_data["items_snapshot"][0]["difference_qty"] == -2.0
    assert inv_data["items_snapshot"][0]["requester_difference_qty"] == 0.0

    # 5.1 Feed isolated Requester Balance (Saldo do Inventário)
    req_bal_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv_id}/requester-balance",
        headers=headers,
        json={
            "items": [{"material_id": mat_id, "requester_qty": 4.0}],
        },
    )
    assert req_bal_resp.status_code == 200
    req_bal_inv = req_bal_resp.json()
    assert req_bal_inv["items_snapshot"][0]["requester_qty"] == 4.0
    assert req_bal_inv["items_snapshot"][0]["requester_difference_qty"] == -4.0

    count_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv_id}/count",
        headers=headers,
        json={
            "items": [{"material_id": mat_id, "counted_qty": 5.0}],
            "close_and_adjust": True,
        },
    )
    assert count_resp.status_code == 200
    closed_inv = count_resp.json()
    assert closed_inv["status"] == "CLOSED"
    assert closed_inv["items_snapshot"][0]["counted_qty"] == 5.0
    assert closed_inv["items_snapshot"][0]["requester_qty"] == 4.0
    assert closed_inv["items_snapshot"][0]["difference_qty"] == 3.0
    assert closed_inv["items_snapshot"][0]["requester_difference_qty"] == 1.0

    # Verify depot balance remains 2.0 (untouched by inventory counting)
    boot3 = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert boot3["kpis"]["total_balance"] == 2.0


@pytest.mark.asyncio
async def test_suprimentos_depot_requester_inheritance_and_inventory_material_filtering(
    client: AsyncClient,
) -> None:
    workspace_id, headers = await _setup_workspace(client)

    # 1. Create a Requester Person with corporate name + trade/profile name (e.g., ALLOHA FIBRA)
    person_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/pessoas/items",
        headers=headers,
        json={
            "name": "DB3 SERVICOS DE TELECOMUNICACOES S.A",
            "profile_name": "ALLOHA FIBRA",
            "person_type": "PJ",
            "is_requester": True,
        },
    )
    assert person_resp.status_code in (200, 201)
    requester_id = person_resp.json()["id"]

    # 2. Create P1 (with requester_person_id) -> P2 (inherits) -> P3 (inherits)
    p1_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "CGM ALLOHA",
            "position_level": 1,
            "requester_person_id": requester_id,
        },
    )
    assert p1_resp.status_code == 200
    p1_id = p1_resp.json()["id"]

    p2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "PR-PA-BELEM",
            "position_level": 2,
            "parent_id": p1_id,
        },
    )
    assert p2_resp.status_code == 200
    p2_data = p2_resp.json()
    assert p2_data["requester_person_id"] == requester_id

    p3_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/depots",
        headers=headers,
        json={
            "name": "PARAUAPEBAS - B2B",
            "code": "20408",
            "position_level": 3,
            "parent_id": p2_data["id"],
        },
    )
    assert p3_resp.status_code == 200
    p3_data = p3_resp.json()
    assert p3_data["requester_person_id"] == requester_id
    assert p3_data["requester_person_name"] == "ALLOHA FIBRA"

    # 3. Create 1 material linked to ALLOHA FIBRA and 1 material NOT linked to ALLOHA FIBRA
    mat_linked_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "CABO OPTICO ASU 80 12FO",
            "code": "MAT-ALLOHA-01",
            "requester_codes": [
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX200237",
                },
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX999999",
                },
            ],
        },
    )
    assert mat_linked_resp.status_code == 200
    mat_linked_id = mat_linked_resp.json()["id"]

    mat_unlinked_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "MATERIAL AVULSO SEM VINCULO",
            "code": "MAT-OTHER-99",
            "requester_codes": [],
        },
    )
    assert mat_unlinked_resp.status_code == 200

    # 4. Open inventory on P3 depot -> must link ALLOHA FIBRA and include only linked material
    inv_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories",
        headers=headers,
        json={"depot_id": p3_data["id"], "notes": "Inventário Alloha"},
    )
    assert inv_resp.status_code == 200
    inv = inv_resp.json()
    assert inv["requester_person_id"] == requester_id
    assert inv["requester_person_name"] == "ALLOHA FIBRA"
    assert inv["material_total"] == 1
    assert len(inv["items_snapshot"]) == 1
    assert inv["items_snapshot"][0]["code"] == "MAT-ALLOHA-01"
    assert inv["items_snapshot"][0]["requester_code"] == "ATFX200237"

    # 5. Reorder requester_codes to promote ATFX999999 as the new Principal code for ALLOHA FIBRA
    upd_mat_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials/{mat_linked_id}",
        headers=headers,
        json={
            "requester_codes": [
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX999999",
                },
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX200237",
                },
            ]
        },
    )
    assert upd_mat_resp.status_code == 200
    assert upd_mat_resp.json()["requester_codes"][0]["code"] == "ATFX999999"

    # Existing open inventory must immediately reflect the new Principal code
    boot_after_reorder = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
        headers=headers,
    )
    assert boot_after_reorder.status_code == 200
    inv_after = next(
        i for i in boot_after_reorder.json()["inventories"] if i["id"] == inv["id"]
    )
    assert inv_after["items_snapshot"][0]["requester_code"] == "ATFX999999"

    # 6. Feed negative requester_qty (-2), close inventory, and test 3. Justificar Faltas + .xlsx export
    await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv['id']}/requester-balance",
        headers=headers,
        json={"items": [{"material_id": mat_linked_id, "requester_qty": -2.0}]},
    )
    await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv['id']}/count",
        headers=headers,
        json={
            "items": [{"material_id": mat_linked_id, "counted_qty": 0.0}],
            "close_and_adjust": True,
        },
    )

    just_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv['id']}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_linked_id,
                    "justifications": [
                        {
                            "serial_number": "SK1ECE966382",
                            "quantity": 1.0,
                            "protocol": "26032026-75905",
                            "work_order_ref": "ATRIX-264251",
                            "occurrence_type": "APLICADO EM CAMPO",
                            "notes": "https://app.redepronta.com/u/rfo/XV8Ksze?fls=11",
                        },
                        {
                            "serial_number": "HEY091YDSZS",
                            "quantity": 1.0,
                            "protocol": "",
                            "work_order_ref": "",
                            "occurrence_type": "MATERIAL EM CARGA",
                            "notes": "MATERIAL EM CARGA",
                        },
                    ],
                }
            ]
        },
    )
    assert just_resp.status_code == 200
    just_inv = just_resp.json()
    assert just_inv["status"] == "CLOSED"
    snap_item = just_inv["items_snapshot"][0]
    assert snap_item["requester_qty"] == -2.0
    assert snap_item["justified_qty"] == 2.0
    assert snap_item["remaining_to_justify_qty"] == 0.0
    assert len(snap_item["justifications"]) == 2
    assert snap_item["justifications"][0]["protocol"] == "26032026-75905"
    assert snap_item["justifications"][0]["occurrence_type"] == "APLICADO EM CAMPO"

    # Export .xlsx and verify contents
    xlsx_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv['id']}/justifications/export-xlsx",
        headers=headers,
    )
    assert xlsx_resp.status_code == 200
    assert (
        xlsx_resp.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(xlsx_resp.content) > 500
    from src.slices.storage.service import parse_spreadsheet_bytes

    sheets = parse_spreadsheet_bytes(xlsx_resp.content, filename="justificativas.xlsx")
    assert len(sheets) == 1
    assert sheets[0].name == "JUSTIFICATIVAS"
    rows = sheets[0].rows
    assert rows[0][:8] == [
        "DESCRIÇÃO DE MATERIAL",
        "CÓDIGO",
        "SERIAL",
        "QTD",
        "PROTOCOLO",
        "OS",
        "TIPO DE JUSTIFICATIVA",
        "OBSERVAÇÃO",
    ]
    assert rows[1][0] == "CABO OPTICO ASU 80 12FO"
    assert rows[1][1] == "ATFX999999"
    assert rows[1][3] == ""
    assert rows[2][2] == "SK1ECE966382"
    assert rows[2][3] == "1"
    assert rows[2][4] == "26032026-75905"
    assert rows[2][5] == "ATRIX-264251"
    assert rows[2][6] == "APLICADO EM CAMPO"
    assert rows[3][2] == "HEY091YDSZS"
    assert rows[3][6] == "MATERIAL EM CARGA"

    import io
    import xml.etree.ElementTree as ET
    import zipfile

    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(xlsx_resp.content), "r") as zf:
        styles_content = zf.read("xl/styles.xml").decode("utf-8")
        sheet_content = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert 'fgColor rgb="FFD9D9D9"' in styles_content
        assert 'fgColor rgb="FFA6A6A6"' not in styles_content

        styles_root = ET.fromstring(styles_content)
        xf_nodes = styles_root.findall("./main:cellXfs/main:xf", ns)
        xf_horiz = []
        for xf in xf_nodes:
            align = xf.find("main:alignment", ns)
            xf_horiz.append(align.attrib.get("horizontal") if align is not None else None)

        sheet_root = ET.fromstring(sheet_content)
        col_a_node = sheet_root.find("./main:cols/main:col[@min='1']", ns)
        assert col_a_node is not None
        assert xf_horiz[int(col_a_node.attrib["style"])] == "left"

        cell_styles = {
            c.attrib["r"]: int(c.attrib["s"])
            for c in sheet_root.findall(".//main:sheetData/main:row/main:c", ns)
        }
        # Linha 1 (cabeçalho verde A1) e Coluna B (CÓDIGO em B2) permanecem centralizados
        assert xf_horiz[cell_styles["A1"]] == "center"
        assert xf_horiz[cell_styles["B2"]] == "center"
        # A partir da linha 2 (A2 em diante), toda a Coluna A fica alinhada à esquerda
        col_a_rows_from_2 = [
            ref for ref in cell_styles if ref.startswith("A") and ref[1:].isdigit() and int(ref[1:]) >= 2
        ]
        assert len(col_a_rows_from_2) >= 4
        for ref in col_a_rows_from_2:
            assert xf_horiz[cell_styles[ref]] == "left", f"Esperado left em {ref}"

    # Attempt to exceed 0 (shortage is -2.0, justifying 2.5 must be rejected with 400)
    exceed_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv['id']}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_linked_id,
                    "justifications": [
                        {
                            "serial_number": "SK1ECE966382",
                            "quantity": 2.5,
                            "protocol": "26032026-75905",
                            "work_order_ref": "ATRIX-264251",
                            "occurrence_type": "APLICADO EM CAMPO",
                            "notes": "Excedendo a falta",
                        }
                    ],
                }
            ]
        },
    )
    assert exceed_resp.status_code == 400
    assert "não pode ultrapassar a falta inicial" in exceed_resp.json()["detail"]

    # 7. Serialized material: QTD must be immutable at 1, Serial mandatory and unique
    mat_serial_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/materials",
        headers=headers,
        json={
            "name": "ROTEADOR BORDA MIKROTIK HEX S",
            "code": "MAT-SERIAL-01",
            "has_serial_number": True,
            "requester_codes": [
                {
                    "requester_person_id": requester_id,
                    "requester_name": "ALLOHA FIBRA",
                    "code": "ATFX777001",
                }
            ],
        },
    )
    assert mat_serial_resp.status_code == 200
    mat_serial_id = mat_serial_resp.json()["id"]

    inv2_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories",
        headers=headers,
        json={"depot_id": p3_data["id"], "notes": "Inventário Serializados"},
    )
    assert inv2_resp.status_code == 200
    inv2_id = inv2_resp.json()["id"]

    await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/requester-balance",
        headers=headers,
        json={"items": [{"material_id": mat_serial_id, "requester_qty": -3.0}]},
    )

    # 7a. Reject quantity != 1 on serialized material
    bad_qty_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 2.0,
                            "occurrence_type": "APLICADO EM CAMPO",
                        }
                    ],
                }
            ]
        },
    )
    assert bad_qty_resp.status_code == 400
    assert "imutável em 1" in bad_qty_resp.json()["detail"]

    # 7b. Reject missing serial_number on serialized material
    missing_sn_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "",
                            "quantity": 1.0,
                            "protocol": "26032026-99999",
                            "occurrence_type": "FURTO / ROUBO / EXTRAVIO (B.O.)",
                        }
                    ],
                }
            ]
        },
    )
    assert missing_sn_resp.status_code == 400
    assert "Serial" in missing_sn_resp.json()["detail"]

    # 7c. Reject duplicate serial_number (case-insensitive)
    dup_sn_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 1.0,
                            "occurrence_type": "APLICADO EM CAMPO",
                        },
                        {
                            "serial_number": "sn-mk-001",
                            "quantity": 1.0,
                            "occurrence_type": "MATERIAL EM CARGA",
                        },
                    ],
                }
            ]
        },
    )
    assert dup_sn_resp.status_code == 400
    assert "duplicado" in dup_sn_resp.json()["detail"]

    # 7d. Valid partial justification of 2 out of 3 serialized units (each immutable at 1)
    ok_sn_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 1.0,
                            "protocol": "26032026-10001",
                            "work_order_ref": "OS-101",
                            "occurrence_type": "APLICADO EM CAMPO",
                        },
                        {
                            "serial_number": "SN-MK-002",
                            "quantity": 1.0,
                            "occurrence_type": "MATERIAL EM CARGA",
                        },
                    ],
                }
            ]
        },
    )
    assert ok_sn_resp.status_code == 200
    serial_snap = next(
        r for r in ok_sn_resp.json()["items_snapshot"] if r["material_id"] == mat_serial_id
    )
    assert serial_snap["has_serial_number"] is True
    assert serial_snap["justified_qty"] == 2.0
    assert serial_snap["remaining_to_justify_qty"] == -1.0
    assert [j["quantity"] for j in serial_snap["justifications"]] == [1.0, 1.0]

    # 8. Cadastro de Tipo de Justificativa (/sup/justificativas): seed, padrão único, uso dinâmico e preservação histórica
    jt_list_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/justification-types",
        headers=headers,
    )
    assert jt_list_resp.status_code == 200
    jt_initial = jt_list_resp.json()
    assert len(jt_initial) == 7
    defaults_initial = [jt for jt in jt_initial if jt["is_default"]]
    assert len(defaults_initial) == 1
    assert defaults_initial[0]["name"] == "APLICADO EM CAMPO"

    # Rejeita tipo não cadastrado com mensagem canônica 'Tipo de justificativa inválido'
    invalid_type_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 1.0,
                            "occurrence_type": "MOTIVO INEXISTENTE",
                        }
                    ],
                }
            ]
        },
    )
    assert invalid_type_resp.status_code == 400
    assert "Tipo de justificativa inválido" in invalid_type_resp.json()["detail"]

    # Cria novo Tipo de Justificativa marcado como Padrão Inicial -> desmarca o anterior
    jt_create_resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/justification-types",
        headers=headers,
        json={
            "name": "SINISTRO CLIMÁTICO",
            "description": "Danos severos por descarga elétrica ou vendaval",
            "is_default": True,
            "is_active": True,
        },
    )
    assert jt_create_resp.status_code == 200
    jt_custom = jt_create_resp.json()
    assert jt_custom["code"] == 8
    assert jt_custom["is_default"] is True

    boot_after_jt = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/bootstrap",
            headers=headers,
        )
    ).json()
    assert len(boot_after_jt["justification_types"]) == 8
    assert [
        jt["name"] for jt in boot_after_jt["justification_types"] if jt["is_default"]
    ] == ["SINISTRO CLIMÁTICO"]

    # Salva justificativa usando o novo tipo customizado
    custom_use_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 1.0,
                            "occurrence_type": "SINISTRO CLIMÁTICO",
                        },
                        {
                            "serial_number": "SN-MK-002",
                            "quantity": 1.0,
                            "occurrence_type": "MATERIAL EM CARGA",
                        },
                    ],
                }
            ]
        },
    )
    assert custom_use_resp.status_code == 200

    # Inativa 'SINISTRO CLIMÁTICO': promove outro ativo a padrão, mas preserva histórico já salvo no snapshot
    jt_disable_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/justification-types/{jt_custom['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert jt_disable_resp.status_code == 200
    assert jt_disable_resp.json()["is_active"] is False
    assert jt_disable_resp.json()["is_default"] is False

    jt_after_disable = (
        await client.get(
            f"/api/v1/workspaces/{workspace_id}/suprimentos/justification-types",
            headers=headers,
        )
    ).json()
    assert [jt["name"] for jt in jt_after_disable if jt["is_default"]] == [
        "APLICADO EM CAMPO"
    ]

    # Inventário histórico que já continha 'SINISTRO CLIMÁTICO' continua aceitando atualização sem quebrar
    hist_preserve_resp = await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications",
        headers=headers,
        json={
            "items": [
                {
                    "material_id": mat_serial_id,
                    "justifications": [
                        {
                            "serial_number": "SN-MK-001",
                            "quantity": 1.0,
                            "occurrence_type": "SINISTRO CLIMÁTICO",
                        },
                        {
                            "serial_number": "SN-MK-002",
                            "quantity": 1.0,
                            "occurrence_type": "MATERIAL EM CARGA",
                        },
                        {
                            "serial_number": "SN-MK-003",
                            "quantity": 1.0,
                            "occurrence_type": "APLICADO EM CAMPO",
                        },
                    ],
                }
            ]
        },
    )
    assert hist_preserve_resp.status_code == 200

    # 9. Exportação .xlsx omite materiais com falta que não receberam nenhuma justificativa preenchida
    await client.put(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/requester-balance",
        headers=headers,
        json={
            "items": [
                {"material_id": mat_serial_id, "requester_qty": -3.0},
                {"material_id": mat_linked_id, "requester_qty": -5.0},
            ]
        },
    )
    xlsx2_resp = await client.get(
        f"/api/v1/workspaces/{workspace_id}/suprimentos/inventories/{inv2_id}/justifications/export-xlsx",
        headers=headers,
    )
    assert xlsx2_resp.status_code == 200
    sheets2 = parse_spreadsheet_bytes(xlsx2_resp.content, filename="justificativas2.xlsx")
    flat_names2 = [r[0] for r in sheets2[0].rows if r]
    assert "ROTEADOR BORDA MIKROTIK HEX S" in flat_names2
    assert "CABO OPTICO ASU 80 12FO" not in flat_names2
    assert sheets2[0].rows[1][3] == ""






