"""Ingestão de mídias de grupos WhatsApp para o módulo RDO e sincronização somente-leitura no banco local."""

from __future__ import annotations

import datetime
import uuid
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.slices.rdo.calc_service import (
    eh_evidencia_fusao,
    normalizar_codigo_elemento_pop,
    normalizar_data_iso_estrita,
)
from src.slices.rdo.fotos_service import extrair_codigo_elemento_pop
from src.slices.rdo.mesa_service import (
    _ensure_obra,
    _get_or_create_diario_para_data,
    garantir_elemento_mesa_e_fusoes,
    recalcular_fusoes_dias_do_elemento,
    verificar_foto_bloqueada_por_reprovacao,
)
from src.slices.rdo.models import RdoEvidencia, RdoObra, RdoPessoaObraGrupo
from src.slices.storage.models import StorageFileModuleLink, StoredFile
from src.slices.storage.module_hub import ensure_file_module_link
from src.slices.whatsapp.media_storage_bridge import extract_stored_file_id_from_url
from src.slices.whatsapp.models import WhatsAppConversation, WhatsAppMessage

_SP_TZ = ZoneInfo("America/Sao_Paulo")


def _extract_date_time_sp(occurred_at: datetime.datetime | None) -> tuple[str, str]:
    dt = occurred_at or datetime.datetime.now(datetime.UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.UTC)
    dt_sp = dt.astimezone(_SP_TZ)
    return (dt_sp.strftime("%Y-%m-%d"), dt_sp.strftime("%H:%M"))


async def ingest_whatsapp_media_for_rdo(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    group_jid: str,
    wa_message_id: str | None,
    sender_name: str | None,
    caption: str | None,
    stored_file: StoredFile,
    occurred_at: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Ingere uma mídia persistida de grupo WhatsApp (`@g.us`) para as obras vinculadas no RDO.

    Totalmente idempotente e segura:
    - Não faz chamadas HTTP externas nem registra webhooks.
    - Deduplica por `(obra_id, wa_message_id)` ou `(obra_id, checksum_sha256, data_msg)`.
    - Respeita regra de data de corte da reprovação (`v1.0.59`): se `data_msg <= data_corte`, salva oculta;
      se `data_msg > data_corte`, libera automaticamente o elemento para `conciliado` mantendo fotos antigas ocultas.
    """
    jid_clean = (group_jid or "").strip()
    if not jid_clean or not jid_clean.lower().endswith("@g.us"):
        return {"ingested": 0, "duplicates": 0, "evidencia_ids": [], "reason": "not_group"}

    ct = (stored_file.content_type or "").lower()
    if ct and not ct.startswith("image/"):
        return {"ingested": 0, "duplicates": 0, "evidencia_ids": [], "reason": "not_image"}

    vinculos = list(
        (
            await session.execute(
                select(RdoPessoaObraGrupo).where(
                    RdoPessoaObraGrupo.workspace_id == workspace_id,
                    RdoPessoaObraGrupo.group_jid == jid_clean,
                    RdoPessoaObraGrupo.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if not vinculos:
        return {"ingested": 0, "duplicates": 0, "evidencia_ids": [], "reason": "unlinked_group"}

    data_iso, hora_str = _extract_date_time_sp(occurred_at)
    caption_norm = normalizar_codigo_elemento_pop((caption or "").strip())
    cod_extraido = extrair_codigo_elemento_pop(caption_norm) or extrair_codigo_elemento_pop(
        stored_file.filename
    )

    ingested_ids: list[uuid.UUID] = []
    duplicates = 0

    for vinc in vinculos:
        obra = (
            await session.execute(
                select(RdoObra).where(
                    RdoObra.id == vinc.obra_id,
                    RdoObra.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if obra is None:
            continue

        # Deduplicação por wa_message_id ou (checksum_sha256 + data_msg)
        if wa_message_id:
            dup_msg = (
                await session.execute(
                    select(RdoEvidencia.id)
                    .where(
                        RdoEvidencia.obra_id == obra.id,
                        RdoEvidencia.wa_message_id == wa_message_id,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if dup_msg is not None:
                duplicates += 1
                continue

        if stored_file.checksum_sha256:
            dup_sha = (
                await session.execute(
                    select(RdoEvidencia.id)
                    .where(
                        RdoEvidencia.obra_id == obra.id,
                        RdoEvidencia.checksum_sha256 == stored_file.checksum_sha256,
                        RdoEvidencia.data_msg == data_iso,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if dup_sha is not None:
                duplicates += 1
                continue

        await ensure_file_module_link(
            session=session,
            workspace_id=workspace_id,
            file_id=stored_file.id,
            module_key="rdo",
            context_group="evidencias",
            context_id=str(obra.id),
            context_label=obra.nome,
            target_route=f"/obras/{obra.id}/fotos",
            external_ref=wa_message_id,
            sender_name=(sender_name or "")[:160] or None,
            caption=caption_norm[:500] or None,
            occurred_at=occurred_at,
        )

        secao_vinc = "fusao" if (vinc.secao or "").strip().lower() == "fusao" else "lancamento"
        if secao_vinc == "fusao":
            if "CEO" in (caption_norm + " " + (cod_extraido or "")).upper():
                elem_auto = "Caixa de Emenda (CEO)"
            elif cod_extraido:
                elem_auto = "CTO - Identificação da Caixa"
            else:
                elem_auto = "Fusão"
        else:
            elem_auto = "Lançamento"

        nome_elem = cod_extraido if secao_vinc == "fusao" else None
        lote_val = cod_extraido

        incluir_rel = True
        if eh_evidencia_fusao(secao_vinc, elem_auto) and (nome_elem or lote_val):
            bloqueada, _, _ = await verificar_foto_bloqueada_por_reprovacao(
                session, obra.id, nome_elem or lote_val, data_iso
            )
            if bloqueada:
                incluir_rel = False

        diario = await _get_or_create_diario_para_data(session, workspace_id, obra, data_iso)

        ev = RdoEvidencia(
            workspace_id=workspace_id,
            obra_id=obra.id,
            rdo_mensal_id=diario.rdo_mensal_id,
            rdo_diario_id=diario.id,
            stored_file_id=stored_file.id,
            prestador_profile_id=vinc.profile_id,
            arquivo_nome=stored_file.filename,
            arquivo_path_legado=stored_file.storage_path,
            hash_md5=(stored_file.checksum_sha256 or str(stored_file.id))[:32],
            checksum_sha256=stored_file.checksum_sha256,
            data_hora=f"{data_iso} {hora_str}:00",
            data_msg=data_iso,
            hora_msg=hora_str,
            remetente=(sender_name or "").strip()[:255] or None,
            mensagem=caption_norm,
            tamanho_bytes=stored_file.file_size_bytes,
            excluida=False,
            elemento=elem_auto,
            nome_elemento=nome_elem,
            lote=lote_val,
            incluir_relatorio=incluir_rel,
            secao=secao_vinc,
            origem="whatsapp",
            auto_classificada=bool(cod_extraido),
            wa_message_id=wa_message_id,
            group_jid=jid_clean,
        )
        session.add(ev)
        await session.flush()
        ingested_ids.append(ev.id)

        liberou = False
        if eh_evidencia_fusao(secao_vinc, elem_auto) and (nome_elem or lote_val):
            res_sync = await garantir_elemento_mesa_e_fusoes(
                session,
                workspace_id,
                obra.id,
                nome_elem or lote_val,
                elemento_ev=elem_auto,
                secao=secao_vinc,
                foto_ativa=incluir_rel,
                data_foto=data_iso,
                foto_obj=ev,
            )
            liberou = bool(res_sync.get("liberado_de_reprovado"))
            if liberou:
                await recalcular_fusoes_dias_do_elemento(
                    session,
                    workspace_id,
                    obra.id,
                    nome_elem or lote_val,
                    datas_extras=[data_iso],
                    restaurar_no_rdo=True,
                )

    return {
        "ingested": len(ingested_ids),
        "duplicates": duplicates,
        "evidencia_ids": ingested_ids,
    }


async def sincronizar_whatsapp_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Sincroniza evidências de grupos vinculados à obra lendo SOMENTE o banco local da fatia `whatsapp`.

    Nunca registra webhooks nem dispara chamadas ao gateway WhatsApp externo (seguro em `dev2` e produção).
    """
    await _ensure_obra(session, workspace_id, obra_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)

    vinculos = list(
        (
            await session.execute(
                select(RdoPessoaObraGrupo).where(
                    RdoPessoaObraGrupo.workspace_id == workspace_id,
                    RdoPessoaObraGrupo.obra_id == obra_id,
                    RdoPessoaObraGrupo.ativo.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    group_jids = sorted({v.group_jid.strip() for v in vinculos if v.group_jid})
    if not group_jids:
        return {
            "sucesso": True,
            "sandbox_whatsapp_readonly": not settings.is_production,
            "grupos_verificados": 0,
            "mensagens_analisadas": 0,
            "novas_evidencias": 0,
            "duplicadas": 0,
            "ignoradas": 0,
        }

    lim = max(1, min(int(limit or 200), 1000))
    msgs_rows = (
        await session.execute(
            select(WhatsAppMessage, WhatsAppConversation.contact_phone)
            .outerjoin(
                WhatsAppConversation,
                WhatsAppConversation.id == WhatsAppMessage.conversation_id,
            )
            .where(
                WhatsAppMessage.workspace_id == workspace_id,
                WhatsAppMessage.media_type == "image",
                WhatsAppMessage.to_phone.in_(group_jids),
            )
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(lim)
        )
    ).all()

    novas = 0
    duplicadas = 0
    ignoradas = 0

    for msg, conv_phone in msgs_rows:
        dt_iso, _ = _extract_date_time_sp(msg.created_at)
        if d_ini and dt_iso < d_ini:
            ignoradas += 1
            continue
        if d_fim and dt_iso > d_fim:
            ignoradas += 1
            continue

        sf_id = extract_stored_file_id_from_url(msg.media_url)
        stored_file: StoredFile | None = None
        if sf_id is not None:
            stored_file = (
                await session.execute(
                    select(StoredFile).where(
                        StoredFile.id == sf_id,
                        StoredFile.workspace_id == workspace_id,
                        StoredFile.is_trashed.is_(False),
                    )
                )
            ).scalar_one_or_none()
        elif msg.external_id:
            link_sf_id = (
                await session.execute(
                    select(StorageFileModuleLink.file_id)
                    .where(
                        StorageFileModuleLink.workspace_id == workspace_id,
                        StorageFileModuleLink.external_ref == msg.external_id,
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if link_sf_id is not None:
                stored_file = (
                    await session.execute(
                        select(StoredFile).where(
                            StoredFile.id == link_sf_id,
                            StoredFile.workspace_id == workspace_id,
                            StoredFile.is_trashed.is_(False),
                        )
                    )
                ).scalar_one_or_none()

        if stored_file is None:
            ignoradas += 1
            continue

        target_jid = msg.to_phone if (msg.to_phone or "").endswith("@g.us") else (conv_phone or "")
        res = await ingest_whatsapp_media_for_rdo(
            session=session,
            workspace_id=workspace_id,
            group_jid=target_jid,
            wa_message_id=msg.external_id or str(msg.id),
            sender_name=msg.sender_name,
            caption=msg.caption or msg.content,
            stored_file=stored_file,
            occurred_at=msg.created_at,
        )
        novas += int(res.get("ingested", 0))
        duplicadas += int(res.get("duplicates", 0))

    return {
        "sucesso": True,
        "sandbox_whatsapp_readonly": not settings.is_production,
        "grupos_verificados": len(group_jids),
        "mensagens_analisadas": len(msgs_rows),
        "novas_evidencias": novas,
        "duplicadas": duplicadas,
        "ignoradas": ignoradas,
    }
