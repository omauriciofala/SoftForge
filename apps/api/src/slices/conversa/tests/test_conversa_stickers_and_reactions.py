import io
import uuid
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import inspect as sa_inspect


def _make_png_bytes(width: int = 800, height: int = 400, color: tuple[int, int, int, int] = (255, 0, 80, 255)) -> bytes:
    img = Image.new("RGBA", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_bytes(width: int = 640, height: int = 480) -> bytes:
    img = Image.new("RGB", (width, height), (30, 144, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _make_animated_gif_bytes(frames_count: int = 3) -> bytes:
    frames = [
        Image.new("RGBA", (200, 200), (255, i * 60 % 255, 40, 255))
        for i in range(frames_count)
    ]
    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=80,
        loop=0,
    )
    return buf.getvalue()


async def _register_and_login(
    client: AsyncClient,
    prefix: str,
    full_name: str,
) -> tuple[str, dict[str, str]]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@softforge.com"
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": full_name},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return email, {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _setup_workspace(
    client: AsyncClient,
) -> tuple[str, dict[str, str], dict[str, str], dict[str, str]]:
    _, owner_h = await _register_and_login(client, "stk_owner", "Owner Sticker")
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "WS Stickers", "slug": f"ws-stk-{uuid.uuid4().hex[:6]}"},
        headers=owner_h,
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    member_email, member_h = await _register_and_login(client, "stk_member", "Maria Souza")
    add_m = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": member_email, "role": "member"},
        headers=owner_h,
    )
    assert add_m.status_code in (200, 201)

    viewer_email, viewer_h = await _register_and_login(client, "stk_viewer", "Viewer Sticker")
    add_v = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": viewer_email, "role": "viewer"},
        headers=owner_h,
    )
    assert add_v.status_code in (200, 201)

    return ws_id, owner_h, member_h, viewer_h


def test_prepare_sticker_webp_conversion_and_passthrough() -> None:
    from src.slices.conversa.sticker_media import is_animated_webp_bytes, prepare_sticker_webp

    # PNG -> WebP 512x512 estático
    png_webp, png_name, png_anim = prepare_sticker_webp(_make_png_bytes(), "foto_teste.png", "image/png")
    assert png_name == "foto_teste.webp"
    assert png_anim is False
    assert is_animated_webp_bytes(png_webp) is False
    with Image.open(io.BytesIO(png_webp)) as im:
        assert im.format == "WEBP"
        assert im.size == (512, 512)

    # JPEG -> WebP 512x512 estático
    jpg_webp, jpg_name, jpg_anim = prepare_sticker_webp(_make_jpeg_bytes(), "selfie.jpg", "image/jpeg")
    assert jpg_name == "selfie.webp"
    assert jpg_anim is False
    with Image.open(io.BytesIO(jpg_webp)) as im:
        assert im.format == "WEBP"
        assert im.size == (512, 512)

    # GIF -> WebP 512x512 animado
    gif_webp, gif_name, gif_anim = prepare_sticker_webp(_make_animated_gif_bytes(4), "dance.gif", "image/gif")
    assert gif_name == "dance.webp"
    assert gif_anim is True
    assert is_animated_webp_bytes(gif_webp) is True
    with Image.open(io.BytesIO(gif_webp)) as im:
        assert im.format == "WEBP"
        assert im.size == (512, 512)
        assert getattr(im, "n_frames", 1) >= 2

    # Pass-through de WebP já pronto
    pass_bytes, pass_name, pass_anim = prepare_sticker_webp(png_webp, "ready.webp", "image/webp")
    assert pass_bytes == png_webp
    assert pass_name == "ready.webp"
    assert pass_anim is False


@pytest.mark.asyncio
async def test_sticker_packs_library_rbac_and_sending_flow(client: AsyncClient) -> None:
    """Valida ORM, CRUD de pacotes, upload em lote, favoritos por usuário, recebidas e envio em grupo/inbox."""
    import src.core.database as core_db

    async with core_db.engine.connect() as conn:
        def _inspect(sync_conn: Any) -> tuple[set[str], set[str], set[str]]:
            insp = sa_inspect(sync_conn)
            return (
                set(insp.get_table_names()),
                {c["name"] for c in insp.get_columns("conversa_thread_messages")},
                {c["name"] for c in insp.get_columns("conversa_whatsapp_group_messages")},
            )

        tables, thr_cols, grp_cols = await conn.run_sync(_inspect)

    assert {"conversa_sticker_packs", "conversa_stickers", "conversa_user_sticker_prefs"} <= tables
    assert "reactions_json" in thr_cols
    assert "reactions_json" in grp_cols

    ws_id, owner_h, member_h, viewer_h = await _setup_workspace(client)
    _, outsider_h = await _register_and_login(client, "stk_outsider", "Outsider")

    # Isolamento multi-tenant e RBAC VIEWER
    assert (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/stickers/library", headers=outsider_h)
    ).status_code == 403
    lib_viewer = await client.get(f"/api/v1/workspaces/{ws_id}/conversa/stickers/library", headers=viewer_h)
    assert lib_viewer.status_code == 200
    assert lib_viewer.json()["packs"] == []

    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs",
            json={"name": "Bloqueado"},
            headers=viewer_h,
        )
    ).status_code == 403

    # MEMBER cria pacote compartilhado do workspace
    pack_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs",
        json={"name": "Atendimento Rápido", "description": "Figurinhas da equipe"},
        headers=member_h,
    )
    assert pack_resp.status_code == 201
    pack_id = pack_resp.json()["id"]

    # Upload em lote (PNG estático + GIF animado)
    up_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs/{pack_id}/stickers",
        files=[
            ("files", ("bom_dia.png", _make_png_bytes(), "image/png")),
            ("files", ("festa.gif", _make_animated_gif_bytes(3), "image/gif")),
        ],
        data={"keywords": "saudacao comemoracao", "emojis": "👋 🎉"},
        headers=member_h,
    )
    assert up_resp.status_code == 201
    uploaded = up_resp.json()
    assert len(uploaded) == 2
    static_st = uploaded[0]
    anim_st = uploaded[1]
    assert static_st["is_animated"] is False
    assert anim_st["is_animated"] is True
    assert "👋" in static_st["emojis"]

    # Editar figurinha e renomear pacote
    patch_st = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/stickers/{static_st['id']}",
        json={"label": "Bom dia!", "emojis": ["☀️", "👋"], "keywords": "bom dia sol"},
        headers=owner_h,
    )
    assert patch_st.status_code == 200
    assert patch_st.json()["label"] == "Bom dia!"

    patch_pack = await client.patch(
        f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs/{pack_id}",
        json={"name": "Atendimento & Boas-vindas"},
        headers=owner_h,
    )
    assert patch_pack.status_code == 200
    assert patch_pack.json()["name"] == "Atendimento & Boas-vindas"

    # Favoritar individualmente (MEMBER favorita; OWNER ainda não tem como favorita)
    fav_m = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/stickers/favorites/{static_st['stored_file_id']}",
        headers=member_h,
    )
    assert fav_m.status_code == 200
    assert fav_m.json()["is_favorite"] is True

    lib_m = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/stickers/library", headers=member_h)
    ).json()
    lib_o = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/stickers/library", headers=owner_h)
    ).json()
    assert len(lib_m["favorites"]) == 1
    assert len(lib_o["favorites"]) == 0

    # Criar grupo e simular figurinha recebida inbound + envio de figurinha com reply
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": f"120363999{uuid.uuid4().hex[:6]}@g.us",
            "instance_name": "inst-stk",
            "subject": "Grupo Figurinhas",
            "participant_count": 3,
        },
        headers=owner_h,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    # Mensagem inbound com figurinha (popula aba Recebidas)
    in_b64 = __import__("base64").b64encode(_make_png_bytes(512, 512)).decode("ascii")
    in_stk = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
        json={
            "direction": "inbound",
            "sender_jid": "5511999998888@s.whatsapp.net",
            "sender_name": "Cliente Teste",
            "message_type": "sticker",
            "body": "[sticker]",
            "media_data": f"data:image/webp;base64,{in_b64}",
            "media_mime_type": "image/webp",
            "media_filename": "figurinha_cliente.webp",
        },
        headers=owner_h,
    )
    assert in_stk.status_code == 201
    in_stk_data = in_stk.json()
    assert in_stk_data["message_type"] == "sticker"
    assert in_stk_data["stored_file_id"] is not None

    # Salvar figurinha recebida em um pacote via from-file
    save_from_file = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs/{pack_id}/stickers/from-file",
        json={
            "stored_file_id": in_stk_data["stored_file_id"],
            "label": "Figurinha do Cliente",
            "emojis": ["🔥"],
        },
        headers=member_h,
    )
    assert save_from_file.status_code == 201

    # Envio outbound de figurinha no grupo (respeitando reply e sem carimbo *Nome:*)
    with patch(
        "src.slices.conversa.service._dispatch_via_whatsapp_gateway",
        new=AsyncMock(return_value=("WA_OUT_STK_1", "sent", None)),
    ) as mock_gw:
        out_stk = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages",
            json={
                "direction": "outbound",
                "message_type": "sticker",
                "stored_file_id": static_st["stored_file_id"],
                "body": "",
                "quoted_message_id": str(in_stk_data["id"]),
            },
            headers=member_h,
        )
        assert out_stk.status_code == 201
        out_data = out_stk.json()
        assert out_data["message_type"] == "sticker"
        assert out_data["body"] == "[sticker]"
        assert "*Maria Souza:*" not in out_data["body"]
        assert mock_gw.await_count == 1
        call_kwargs = mock_gw.await_args.kwargs
        assert call_kwargs["media_type"] == "sticker"
        assert call_kwargs["text_body"] == ""

    # Envio outbound de figurinha em Thread 1:1 (/crm/inbox)
    contact_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={"name": "Contato Sticker", "wa_identity": "5511988887777", "phone": "5511988887777"},
        headers=owner_h,
    )
    assert contact_resp.status_code == 201
    thread_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": contact_resp.json()["id"], "channel": "whatsapp"},
        headers=owner_h,
    )
    assert thread_resp.status_code == 201
    thread_id = thread_resp.json()["id"]

    thr_stk = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages",
        json={
            "message_type": "sticker",
            "stored_file_id": anim_st["stored_file_id"],
            "body": "",
        },
        headers=member_h,
    )
    assert thr_stk.status_code == 201
    assert thr_stk.json()["message_type"] == "sticker"
    assert thr_stk.json()["body"] == "[sticker]"

    # Biblioteca atualizada: Recentes do MEMBER tem 2 figurinhas, Recebidas inclui figurinha recebida
    lib_after = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/stickers/library", headers=member_h)
    ).json()
    assert len(lib_after["recents"]) >= 2
    received_ids = {item["stored_file_id"] for item in lib_after["received"]}
    assert in_stk_data["stored_file_id"] in received_ids

    # Desfavoritar, excluir figurinha e excluir pacote
    unfav = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/stickers/favorites/{static_st['stored_file_id']}",
        headers=member_h,
    )
    assert unfav.status_code == 200
    assert unfav.json()["is_favorite"] is False

    del_st = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/stickers/{static_st['id']}",
        headers=member_h,
    )
    assert del_st.status_code == 204

    del_pack = await client.delete(
        f"/api/v1/workspaces/{ws_id}/conversa/sticker-packs/{pack_id}",
        headers=member_h,
    )
    assert del_pack.status_code == 204


@pytest.mark.asyncio
async def test_group_and_thread_message_reactions_outbound_and_webhook_inbound(
    client: AsyncClient,
) -> None:
    """Valida envio/remoção de reações em Grupo e Inbox + espelhamento do webhook whatsapp.message.reaction."""
    import src.core.database as core_db
    from src.slices.conversa.models import ConversaThreadMessage, ConversaWhatsAppGroupMessage
    from src.slices.whatsapp.models import WhatsAppInstance
    from src.slices.whatsapp.schemas import WhatsAppWebhookPayload
    from src.slices.whatsapp.service import handle_webhook_event

    ws_id, owner_h, member_h, viewer_h = await _setup_workspace(client)
    ws_uuid = uuid.UUID(ws_id)

    async with core_db.AsyncSessionLocal() as session:
        inst = WhatsAppInstance(
            workspace_id=ws_uuid,
            name="inst-react",
            phone_number="5511999990000",
            status="connected",
            webhook_secret="test-secret",
            is_active=True,
        )
        session.add(inst)
        await session.flush()
        inst_id = inst.id
        await session.commit()

    # Grupo + mensagem inbound com external_id real
    grp_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/groups",
        json={
            "group_jid": f"120363777{uuid.uuid4().hex[:6]}@g.us",
            "instance_name": "inst-react",
            "subject": "Grupo Reações",
            "participant_count": 4,
        },
        headers=owner_h,
    )
    assert grp_resp.status_code == 201
    group_id = grp_resp.json()["id"]

    async with core_db.AsyncSessionLocal() as session:
        grp_msg = ConversaWhatsAppGroupMessage(
            workspace_id=ws_uuid,
            group_id=uuid.UUID(group_id),
            sender_jid="5511977776666@s.whatsapp.net",
            sender_name="João Cliente",
            sender_phone="5511977776666",
            direction="inbound",
            message_type="text",
            body="Tudo certo por aí?",
            external_id="WA_GRP_MSG_100",
            status="delivered",
        )
        session.add(grp_msg)
        await session.commit()
        await session.refresh(grp_msg)
        grp_msg_id = str(grp_msg.id)

    # VIEWER não pode reagir
    assert (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages/{grp_msg_id}/reactions",
            json={"emoji": "👍"},
            headers=viewer_h,
        )
    ).status_code == 403

    # MEMBER envia reação no grupo -> gateway recebe sender_jid do remetente inbound
    with patch(
        "src.slices.conversa.service._dispatch_reaction_via_whatsapp_gateway",
        new=AsyncMock(return_value=None),
    ) as mock_react:
        r_add = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages/{grp_msg_id}/reactions",
            json={"emoji": "👍"},
            headers=member_h,
        )
        assert r_add.status_code == 200
        assert r_add.json()["reactions_json"]["me"]["emoji"] == "👍"
        assert mock_react.await_count == 1
        assert mock_react.await_args.kwargs["sender_jid"] == "5511977776666@s.whatsapp.net"

        # Remover reação enviando emoji vazio
        r_del = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages/{grp_msg_id}/reactions",
            json={"emoji": ""},
            headers=member_h,
        )
        assert r_del.status_code == 200
        assert "me" not in r_del.json()["reactions_json"]

    # Thread 1:1 + mensagem outbound com external_id real
    c_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/contacts",
        json={"name": "Ana Inbox", "wa_identity": "5511966665555", "phone": "5511966665555"},
        headers=owner_h,
    )
    assert c_resp.status_code == 201
    t_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/conversa/threads",
        json={"contact_id": c_resp.json()["id"], "channel": "whatsapp"},
        headers=owner_h,
    )
    assert t_resp.status_code == 201
    thread_id = t_resp.json()["id"]

    async with core_db.AsyncSessionLocal() as session:
        thr_msg = ConversaThreadMessage(
            workspace_id=ws_uuid,
            thread_id=uuid.UUID(thread_id),
            direction="outbound",
            sender_type="operator",
            sender_name="Maria Souza",
            message_type="text",
            body="Segue o comprovante",
            external_id="WA_THR_MSG_200",
            status="sent",
        )
        session.add(thr_msg)
        await session.commit()
        await session.refresh(thr_msg)
        thr_msg_id = str(thr_msg.id)

    with patch(
        "src.slices.conversa.service._dispatch_reaction_via_whatsapp_gateway",
        new=AsyncMock(return_value=None),
    ) as mock_thr_react:
        tr_add = await client.post(
            f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages/{thr_msg_id}/reactions",
            json={"emoji": "❤️"},
            headers=member_h,
        )
        assert tr_add.status_code == 200
        assert tr_add.json()["reactions_json"]["me"]["emoji"] == "❤️"
        assert mock_thr_react.await_args.kwargs["sender_jid"] == ""

    # Webhook inbound whatsapp.message.reaction atualiza ConversaWhatsAppGroupMessage e ConversaThreadMessage
    async with core_db.AsyncSessionLocal() as session:
        await handle_webhook_event(
            session,
            WhatsAppWebhookPayload(
                event="whatsapp.message.reaction",
                payload={
                    "instance_id": str(inst_id),
                    "is_group": True,
                    "is_from_me": False,
                    "sender_jid": "5511912345678@s.whatsapp.net",
                    "sender_phone": "5511912345678",
                    "target_message_id": "WA_GRP_MSG_100",
                    "emoji": "😂",
                },
            ),
        )
        await handle_webhook_event(
            session,
            WhatsAppWebhookPayload(
                event="whatsapp.message.reaction",
                payload={
                    "instance_id": str(inst_id),
                    "is_group": False,
                    "is_from_me": False,
                    "sender_jid": "5511966665555@s.whatsapp.net",
                    "sender_phone": "5511966665555",
                    "target_message_id": "WA_THR_MSG_200",
                    "emoji": "🙏",
                },
            ),
        )
        await session.commit()

    grp_msgs = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/groups/{group_id}/messages", headers=owner_h)
    ).json()
    assert grp_msgs[0]["reactions_json"]["5511912345678"]["emoji"] == "😂"

    thr_msgs = (
        await client.get(f"/api/v1/workspaces/{ws_id}/conversa/threads/{thread_id}/messages", headers=owner_h)
    ).json()
    assert thr_msgs[0]["reactions_json"]["5511966665555"]["emoji"] == "🙏"
