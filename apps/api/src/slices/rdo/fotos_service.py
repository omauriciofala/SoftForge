"""Serviço de gestão de evidências fotográficas RDO (listagem, streaming/miniatura Pillow,
upload deduplicado SHA-256 no Storage central ARQ-XXXX, edição individual/lote e auto-organização)."""

from __future__ import annotations

import datetime
import hashlib
import io
import mimetypes
import re
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image as PILImage
from PIL import ImageOps
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.core.errors import AppException, ForbiddenException, NotFoundException
from src.slices.rdo.calc_service import (
    ELEMENTOS_FUSAO_PREFIXOS,
    chave_ordenacao_elemento_fusao,
    eh_evidencia_fusao,
    evidencia_media_urls,
    normalizar_codigo_elemento_mesa_canonico,
    normalizar_codigo_elemento_pop,
    normalizar_data_iso_estrita,
)
from src.slices.rdo.deps import RdoActorContext
from src.slices.rdo.mesa_service import (
    _carregar_mapa_prestadores_workspace,
    _ensure_obra,
    _get_or_create_diario_para_data,
    classificar_area_evidencia,
    formatar_data_iso_para_br,
    formatar_mensagem_bloqueio_reprovacao,
    garantir_elemento_mesa_e_fusoes,
    interpretar_filtro_prestador,
    normalizar_data_iso_curta,
    recalcular_fusoes_dias_do_elemento,
    verificar_foto_bloqueada_por_reprovacao,
)
from src.slices.rdo.midia_nuvem import carregar_tiers_evidencias
from src.slices.rdo.models import RdoEvidencia, RdoProjetoElemento
from src.slices.rdo.trecho_sync import (
    CAMPOS_BOBINA,
    CAMPOS_TRECHO,
    ChaveLote,
    carregar_dados_bobina,
    chave_trecho,
    sincronizar_trechos,
    vincular_foto_bobina,
)
from src.slices.storage.cloud_tier import ensure_file_local_hydrated
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile
from src.slices.storage.module_hub import ingest_or_link_module_file

ALLOWED_IMAGE_EXTS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_IMAGE_UPLOAD_BYTES = 50 * 1024 * 1024

_POP_CODE_EXTRACT_RE = re.compile(
    r"\bPOP[0-9O]+(?:\s*[-.]\s*(?:FH|P|L|R|C|CEO|CTO|DIO|SP|LR|B)[A-Za-z0-9./]*)+",
    re.IGNORECASE,
)


def extrair_codigo_elemento_pop(texto: str | None) -> str | None:
    """Extrai o primeiro código POP válido de uma legenda ou nome de arquivo preservando barras `/`."""
    if not texto:
        return None
    m = _POP_CODE_EXTRACT_RE.search(str(texto))
    if not m:
        return None
    return normalizar_codigo_elemento_pop(m.group(0).strip())


def normalizar_potencia_dbm(valor: float | None) -> float | None:
    """Padroniza leitura óptica em dBm (valores positivos típicos 0..60 viram negativos)."""
    if valor is None:
        return None
    v = round(float(valor), 2)
    if 0 < v <= 60:
        return -v
    return v


def validar_upload_imagem_segura(filename: str | None, raw_bytes: bytes) -> tuple[str, str]:
    """Valida extensão permitida, limite de 50 MB e bloqueia conteúdo HTML/SVG/script."""
    ext = Path(filename or "foto.jpg").suffix.lower() or ".jpg"
    if ext not in ALLOWED_IMAGE_EXTS:
        raise AppException(
            message="Formato de imagem inválido. Permitidos apenas: .jpg, .jpeg, .png e .webp.",
            status_code=400,
            code="INVALID_IMAGE_FORMAT",
        )
    if not raw_bytes or len(raw_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise AppException(
            message="Arquivo vazio ou excede o limite de 50 MB.",
            status_code=400,
            code="INVALID_IMAGE_SIZE",
        )
    head_sniff = raw_bytes[:512].lstrip().lower()
    if head_sniff.startswith((b"<html", b"<!doctype", b"<script", b"<svg", b"<?xml")):
        raise AppException(
            message="Conteúdo HTML/SVG/script não permitido em upload de imagem.",
            status_code=400,
            code="FORBIDDEN_IMAGE_CONTENT",
        )
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }
    return (ext, mime_map.get(ext, "image/jpeg"))


def serialize_evidencia_item(
    ev: RdoEvidencia,
    *,
    pessoas_map: dict[uuid.UUID, dict[str, Any]],
    mesa_qtd_fusoes_map: dict[str, int] | None = None,
    stored_code: str | None = None,
    tier_map: dict[Any, str] | None = None,
    bobina: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Serializa uma evidência para payloads JSON de listagem e edição."""
    dt_iso = normalizar_data_iso_curta(ev.data_msg)
    qtd_fus = ev.qtd_fusoes
    if mesa_qtd_fusoes_map and eh_evidencia_fusao(ev.secao, ev.elemento):
        ck = normalizar_codigo_elemento_mesa_canonico(
            (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        )
        if ck and ck in mesa_qtd_fusoes_map:
            qtd_fus = mesa_qtd_fusoes_map[ck]

    p_nome = (
        pessoas_map.get(ev.prestador_profile_id, {}).get("nome")
        if ev.prestador_profile_id
        else None
    )
    return {
        "id": ev.id,
        "legacy_id": ev.legacy_id,
        "obra_id": ev.obra_id,
        "rdo_mensal_id": ev.rdo_mensal_id,
        "rdo_diario_id": ev.rdo_diario_id,
        "stored_file_code": stored_code,
        "prestador_profile_id": ev.prestador_profile_id,
        "prestador_nome": p_nome,
        "projeto_elemento_id": ev.projeto_elemento_id,
        "arquivo_nome": ev.arquivo_nome,
        **evidencia_media_urls(ev, tier_map),
        "checksum_sha256": ev.checksum_sha256,
        "data_msg": dt_iso or ev.data_msg,
        "data_formatada": formatar_data_iso_para_br(dt_iso),
        "hora_msg": ev.hora_msg,
        "remetente": ev.remetente,
        "mensagem": ev.mensagem,
        "secao": ev.secao or "lancamento",
        "elemento": ev.elemento,
        "nome_elemento": ev.nome_elemento,
        "lote": ev.lote,
        "funcao_bobina": ev.funcao_bobina,
        "metro": ev.metro,
        "qtd_fusoes": qtd_fus,
        "incluir_relatorio": bool(ev.incluir_relatorio),
        "excluida": bool(ev.excluida),
        "auto_classificada": bool(ev.auto_classificada),
        "legenda_manual": bool(ev.legenda_manual),
        "posicao": ev.posicao,
        "origem": ev.origem or "whatsapp",
        "group_jid": ev.group_jid,
        "wa_message_id": ev.wa_message_id,
        "lote_cabo_id": ev.lote_cabo_id,
        "tipo_cabo_id": None,
        "tipo_cabo_nome": None,
        "lote_metro_inicio": None,
        "lote_metro_fim": None,
        **(bobina or {}),
    }


def _sem_caixa(secao: str | None, elemento: str | None, nome: str | None, lote: str | None) -> bool:
    """Foto de CTO ou caixa de emenda (LR/SP) ainda sem o código da caixa."""
    if (elemento or "").strip().upper().startswith("DIO"):
        return False
    if classificar_area_evidencia(secao, elemento, nome) not in ("CTO", "CEO"):
        return False
    return not normalizar_codigo_elemento_mesa_canonico((nome or "").strip() or (lote or "").strip())


async def _fotos_sem_caixa(
    session: AsyncSession, workspace_id: uuid.UUID, obra_id: uuid.UUID
) -> dict[uuid.UUID, uuid.UUID | None]:
    """Evidência sem caixa -> prestador. Ocultas e excluídas já saíram do RDO e não contam."""
    rows = await session.execute(
        select(
            RdoEvidencia.id,
            RdoEvidencia.prestador_profile_id,
            RdoEvidencia.secao,
            RdoEvidencia.elemento,
            RdoEvidencia.nome_elemento,
            RdoEvidencia.lote,
        ).where(
            RdoEvidencia.workspace_id == workspace_id,
            RdoEvidencia.obra_id == obra_id,
            RdoEvidencia.excluida.is_(False),
            RdoEvidencia.incluir_relatorio.is_(True),
        )
    )
    return {ev_id: pid for ev_id, pid, *campos in rows.all() if _sem_caixa(*campos)}


async def listar_fotos_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    data: str | None = None,
    rdo_mensal_id: uuid.UUID | None = None,
    busca: str | None = None,
    elemento: str | None = None,
    secao: str | None = None,
    prestador_id: str | None = None,
    origem: str | None = None,
    incluir_relatorio: bool | None = None,
    lixeira: bool = False,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    sem_caixa: bool = False,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista evidências fotográficas da obra com busca `#legacy_id`, filtros completos e paginação."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)

    busca_str = (busca or "").strip()
    m_id_busca = re.match(r"^(?:#|id(?:\s*#\s*|\s+)?)(\d+)$", busca_str, flags=re.IGNORECASE)
    eh_busca_id_estrita = False
    legacy_id_exato: int | None = None
    uuid_exato: uuid.UUID | None = None

    if m_id_busca:
        legacy_id_exato = int(m_id_busca.group(1))
        eh_busca_id_estrita = True
    elif busca_str:
        try:
            uuid_exato = uuid.UUID(busca_str)
            eh_busca_id_estrita = True
        except ValueError:
            if busca_str.isdigit():
                cand_int = int(busca_str)
                found_leg = (
                    await session.execute(
                        select(RdoEvidencia.id)
                        .where(
                            RdoEvidencia.obra_id == obra_id,
                            RdoEvidencia.legacy_id == cand_int,
                        )
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if found_leg is not None:
                    legacy_id_exato = cand_int
                    eh_busca_id_estrita = True

    stmt = (
        select(RdoEvidencia, StoredFile.code)
        .outerjoin(StoredFile, StoredFile.id == RdoEvidencia.stored_file_id)
        .where(
            RdoEvidencia.workspace_id == workspace_id,
            RdoEvidencia.obra_id == obra_id,
        )
    )

    if eh_busca_id_estrita:
        if uuid_exato is not None:
            stmt = stmt.where(RdoEvidencia.id == uuid_exato)
        elif legacy_id_exato is not None:
            stmt = stmt.where(RdoEvidencia.legacy_id == legacy_id_exato)
    else:
        stmt = stmt.where(RdoEvidencia.excluida.is_(bool(lixeira)))
        if rdo_mensal_id is not None:
            stmt = stmt.where(RdoEvidencia.rdo_mensal_id == rdo_mensal_id)
        if data and data.strip():
            dt_flt = normalizar_data_iso_estrita(data, campo="data", obrigatorio=True)
            stmt = stmt.where(RdoEvidencia.data_msg == dt_flt)
        if d_ini := normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False):
            stmt = stmt.where(RdoEvidencia.data_msg >= d_ini)
        if d_fim := normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False):
            stmt = stmt.where(RdoEvidencia.data_msg <= d_fim)
        if incluir_relatorio is not None:
            stmt = stmt.where(RdoEvidencia.incluir_relatorio.is_(bool(incluir_relatorio)))
        if secao and secao.strip().lower() in ("fusao", "lancamento", "outros"):
            stmt = stmt.where(RdoEvidencia.secao == secao.strip().lower())
        if elemento and elemento.strip():
            el_c = elemento.strip()
            if el_c == "__sem_classificacao__":
                stmt = stmt.where(
                    or_(RdoEvidencia.elemento.is_(None), func.trim(RdoEvidencia.elemento) == "")
                )
            elif el_c == "__auto_classificadas__":
                stmt = stmt.where(RdoEvidencia.auto_classificada.is_(True))
            elif el_c == "__bobinas__":
                stmt = stmt.where(RdoEvidencia.elemento.ilike("Bobina %"))
            else:
                stmt = stmt.where(RdoEvidencia.elemento == el_c)

        modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
        if modo_prest == "sem_prestador":
            stmt = stmt.where(RdoEvidencia.prestador_profile_id.is_(None))
        elif modo_prest == "id" and pid_sel is not None:
            stmt = stmt.where(RdoEvidencia.prestador_profile_id == pid_sel)

        if origem and origem.strip():
            orig_c = origem.strip().lower()
            if orig_c in ("upload", "whatsapp", "evolution_go"):
                stmt = stmt.where(func.coalesce(RdoEvidencia.origem, "whatsapp") == orig_c)

        if busca_str:
            termo = f"%{busca_str}%"
            matching_pids = [
                pid
                for pid, info in pessoas_map.items()
                if busca_str.lower() in str(info.get("nome") or "").lower()
            ]
            conds = [
                RdoEvidencia.nome_elemento.ilike(termo),
                RdoEvidencia.lote.ilike(termo),
                RdoEvidencia.mensagem.ilike(termo),
                RdoEvidencia.remetente.ilike(termo),
                RdoEvidencia.arquivo_nome.ilike(termo),
                RdoEvidencia.elemento.ilike(termo),
            ]
            if matching_pids:
                conds.append(RdoEvidencia.prestador_profile_id.in_(matching_pids))
            stmt = stmt.where(or_(*conds))

    all_matching = (
        await session.execute(
            stmt.order_by(
                RdoEvidencia.data_msg.desc(),
                func.coalesce(RdoEvidencia.posicao, 999999).asc(),
                RdoEvidencia.hora_msg.asc(),
                RdoEvidencia.created_at.asc(),
            )
        )
    ).all()

    fotos_sem_caixa = await _fotos_sem_caixa(session, workspace_id, obra_id)
    if sem_caixa:
        all_matching = [row for row in all_matching if row[0].id in fotos_sem_caixa]

    total_filtrado = len(all_matching)
    lim = max(1, min(int(limit or 200), 2500))
    off = max(0, int(offset or 0))
    page_rows = all_matching[off : off + lim]

    total_obra = int(
        (
            await session.execute(
                select(func.count(RdoEvidencia.id)).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                )
            )
        ).scalar_one()
        or 0
    )
    total_lixeira = int(
        (
            await session.execute(
                select(func.count(RdoEvidencia.id)).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )
    total_auto_classificadas = int(
        (
            await session.execute(
                select(func.count(RdoEvidencia.id)).where(
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.excluida.is_(False),
                    RdoEvidencia.auto_classificada.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )

    orig_rows = (
        await session.execute(
            # Agrupa pela coluna pura: coalesce com literal vira dois parâmetros ($1/$3) e o
            # Postgres rejeita o GROUP BY (ProgrammingError). O nulo vira "whatsapp" abaixo.
            select(RdoEvidencia.origem, func.count(RdoEvidencia.id))
            .where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(bool(lixeira)),
            )
            .group_by(RdoEvidencia.origem)
        )
    ).all()
    contagem_origens: dict[str, int] = {"upload": 0, "whatsapp": 0, "evolution_go": 0}
    for orig_k, cnt in orig_rows:
        ok = str(orig_k or "whatsapp").strip().lower()
        if ok in contagem_origens:
            contagem_origens[ok] += int(cnt or 0)
        else:
            contagem_origens["whatsapp"] += int(cnt or 0)

    mesa_fus_rows = (
        await session.execute(
            select(RdoProjetoElemento.codigo, RdoProjetoElemento.qtd_fusoes).where(
                RdoProjetoElemento.obra_id == obra_id,
                RdoProjetoElemento.qtd_fusoes.is_not(None),
            )
        )
    ).all()
    mesa_qtd_fusoes_map = {
        ck: int(qf)
        for cod, qf in mesa_fus_rows
        if (ck := normalizar_codigo_elemento_mesa_canonico(cod)) and qf is not None
    }

    dt_bounds = (
        await session.execute(
            select(func.min(RdoEvidencia.data_msg), func.max(RdoEvidencia.data_msg)).where(
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.excluida.is_(False),
                RdoEvidencia.data_msg.is_not(None),
            )
        )
    ).one()

    tier_map = await carregar_tiers_evidencias(session, (ev for ev, _ in page_rows))
    bobinas = await carregar_dados_bobina(session, workspace_id, obra_id, [ev for ev, _ in page_rows])
    itens = [
        serialize_evidencia_item(
            ev,
            pessoas_map=pessoas_map,
            mesa_qtd_fusoes_map=mesa_qtd_fusoes_map,
            stored_code=st_code,
            tier_map=tier_map,
            bobina=bobinas.get(ev.id),
        )
        for ev, st_code in page_rows
    ]

    return {
        "obra_id": obra.id,
        "sandbox_whatsapp_readonly": not settings.is_production,
        "total_filtrado": total_filtrado,
        "total_obra": total_obra,
        "total_lixeira": total_lixeira,
        "total_auto_classificadas": total_auto_classificadas,
        "contagem_origens": contagem_origens,
        "total_sem_caixa": len(fotos_sem_caixa),
        "sem_caixa_por_prestador": dict(Counter(str(pid) for pid in fotos_sem_caixa.values())),
        "obra_data_inicio": (obra.data_inicio or "").strip(),
        "obra_data_termino": (obra.data_termino or "").strip(),
        "primeira_foto_data": normalizar_data_iso_curta(dt_bounds[0]),
        "ultima_foto_data": normalizar_data_iso_curta(dt_bounds[1]),
        "limit": lim,
        "offset": off,
        "itens": itens,
    }


async def obter_midia_evidencia(
    session: AsyncSession,
    ctx: RdoActorContext,
    evidencia_id: uuid.UUID,
    *,
    thumb: bool = False,
    if_none_match: str | None = None,
) -> dict[str, Any]:
    """Serve bytes originais ou miniatura WebP/JPEG via Pillow de `StoredFile.storage_path`.

    ACL estrita:
    - Staff (admin/encarregado/operador): qualquer evidência do workspace.
    - Prestador (`Zero-Member`): apenas evidências onde `prestador_profile_id == ctx.profile.id` (senão 403).
    """
    row = (
        await session.execute(
            select(RdoEvidencia, StoredFile)
            .outerjoin(StoredFile, StoredFile.id == RdoEvidencia.stored_file_id)
            .where(
                RdoEvidencia.id == evidencia_id,
                RdoEvidencia.workspace_id == ctx.workspace.id,
            )
        )
    ).one_or_none()
    if row is None:
        raise NotFoundException(message="Evidência fotográfica não encontrada.")

    ev, stored = row
    if not ctx.is_staff:
        if ctx.profile is None or ev.prestador_profile_id != ctx.profile.id:
            raise ForbiddenException(
                message="Você não possui permissão para acessar a mídia desta evidência."
            )

    if stored is None or not stored.storage_path:
        raise NotFoundException(message="Arquivo de mídia não vinculado ao storage central.")

    root = get_local_storage_root()
    target = (root / stored.storage_path.lstrip("/")).resolve()
    if not target.is_relative_to(root):
        raise NotFoundException(message="Arquivo físico da evidência não encontrado no disco.")
    thumb_local: Path | None = None
    if thumb and stored.thumbnail_path:
        cand_t = (root / stored.thumbnail_path.lstrip("/")).resolve()
        if cand_t.is_relative_to(root) and cand_t.is_file():
            thumb_local = cand_t
    if not thumb:
        # Original é uso (ADR-0022): traz do Drive se `cloud_only` e renova a contagem dos 60 dias
        stored = await ensure_file_local_hydrated(session, stored, touch_access=True)
    elif thumb_local is None and not target.is_file():
        # Miniatura nunca dispara download do Drive
        raise NotFoundException(message="Miniatura da evidência indisponível.")
    if (not thumb or thumb_local is None) and not target.is_file():
        raise NotFoundException(message="Arquivo físico da evidência não encontrado no disco.")

    sha_key = stored.checksum_sha256 or ev.checksum_sha256 or ev.hash_md5 or str(ev.id)
    etag = f'"{sha_key[:24]}-{"t1" if thumb else "orig"}"'
    cache_control = "private, max-age=86400"

    if if_none_match and if_none_match.strip() == etag:
        return {
            "not_modified": True,
            "etag": etag,
            "cache_control": cache_control,
            "content": b"",
            "media_type": stored.content_type or "image/jpeg",
            "filename": stored.filename or ev.arquivo_nome,
        }

    if not thumb:
        raw_bytes = target.read_bytes()
        guessed_ct, _ = mimetypes.guess_type(target.name)
        media_type = stored.content_type or guessed_ct or "image/jpeg"
        return {
            "not_modified": False,
            "etag": etag,
            "cache_control": cache_control,
            "content": raw_bytes,
            "media_type": media_type,
            "filename": stored.filename or ev.arquivo_nome,
        }

    # Miniatura sob demanda (ou do thumbnail_path se já gerado) via Pillow
    if thumb_local is not None:
        ct_t = "image/webp" if thumb_local.suffix.lower() == ".webp" else "image/jpeg"
        return {
            "not_modified": False,
            "etag": etag,
            "cache_control": cache_control,
            "content": thumb_local.read_bytes(),
            "media_type": ct_t,
            "filename": thumb_local.name,
        }

    try:
        with PILImage.open(target) as raw_img:
            img = ImageOps.exif_transpose(raw_img)
            img.thumbnail((420, 420), PILImage.Resampling.LANCZOS)
            if img.mode in ("RGBA", "P", "LA"):
                bg = PILImage.new("RGB", img.size, (255, 255, 255))
                if img.mode in ("RGBA", "LA"):
                    bg.paste(img, mask=img.split()[-1])
                else:
                    bg.paste(img)
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")

            buf = io.BytesIO()
            try:
                img.save(buf, format="WEBP", quality=80)
                media_type = "image/webp"
                ext_t = ".webp"
            except Exception:
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=80, optimize=True)
                media_type = "image/jpeg"
                ext_t = ".jpg"
            return {
                "not_modified": False,
                "etag": etag,
                "cache_control": cache_control,
                "content": buf.getvalue(),
                "media_type": media_type,
                "filename": f"{Path(ev.arquivo_nome).stem}_thumb{ext_t}",
            }
    except Exception:
        return {
            "not_modified": False,
            "etag": etag,
            "cache_control": cache_control,
            "content": target.read_bytes(),
            "media_type": stored.content_type or "image/jpeg",
            "filename": stored.filename or ev.arquivo_nome,
        }


async def upload_foto_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    filename: str,
    raw_bytes: bytes,
    uploader_user_id: uuid.UUID | None = None,
    secao: str = "lancamento",
    data_msg: str | None = None,
    hora_msg: str | None = None,
    legenda: str = "",
    elemento: str | None = None,
    nome_elemento: str | None = None,
    lote: str | None = None,
    funcao_bobina: str | None = None,
    metro: float | None = None,
    qtd_fusoes: int | None = None,
    prestador_profile_id: uuid.UUID | None = None,
    incluir_relatorio: bool = True,
    origem: str = "upload",
    atualizar_trecho: bool = True,
) -> dict[str, Any]:
    """Faz upload de foto com deduplicação SHA-256 em `stored_files` (`ARQ-XXXX`),
    link de módulo `rdo/evidencias`, regra de data de corte da reprovação e auto-cadastro MESA."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    _ext, content_type = validar_upload_imagem_segura(filename, raw_bytes)

    secao_clean = "fusao" if (secao or "").strip().lower() == "fusao" else "lancamento"
    data_iso = (
        normalizar_data_iso_estrita(data_msg, campo="data_msg", obrigatorio=True)
        if (data_msg and data_msg.strip())
        else datetime.date.today().isoformat()
    )
    assert data_iso is not None
    hora_clean = (
        (hora_msg or "").strip()[:5]
        if (hora_msg and hora_msg.strip())
        else datetime.datetime.now().strftime("%H:%M")
    )

    legenda_limpa = normalizar_codigo_elemento_pop((legenda or "").strip())
    cod_pop_leg = extrair_codigo_elemento_pop(legenda_limpa) or extrair_codigo_elemento_pop(filename)
    lote_final = (lote or "").strip() or cod_pop_leg

    if elemento and elemento.strip():
        elem_final = elemento.strip()
        if any(elem_final.startswith(p) for p in ELEMENTOS_FUSAO_PREFIXOS):
            secao_clean = "fusao"
    elif secao_clean == "fusao":
        if "CEO" in (legenda_limpa + " " + filename).upper():
            elem_final = "Caixa de Emenda (CEO)"
        elif lote_final and "POP" in lote_final.upper():
            elem_final = "CTO - Identificação da Caixa"
        else:
            elem_final = "Fusão"
    else:
        elem_final = "Lançamento"

    nome_elem_final = (
        normalizar_codigo_elemento_pop(nome_elemento.strip())
        if (nome_elemento and nome_elemento.strip())
        else None
    )
    if secao_clean == "fusao" and not nome_elem_final and lote_final:
        nome_elem_final = normalizar_codigo_elemento_pop(lote_final)

    cod_alvo = nome_elem_final or lote_final
    if incluir_relatorio and eh_evidencia_fusao(secao_clean, elem_final) and cod_alvo:
        bloqueada, data_corte, elem_rep = await verificar_foto_bloqueada_por_reprovacao(
            session, obra_id, cod_alvo, data_iso
        )
        if bloqueada:
            cod_lbl = elem_rep.codigo if elem_rep is not None else cod_alvo
            raise AppException(
                message=formatar_mensagem_bloqueio_reprovacao(cod_lbl, data_corte),
                status_code=400,
                code="FOTO_BLOQUEADA_REPROVACAO",
            )

    diario = await _get_or_create_diario_para_data(session, workspace_id, obra, data_iso)

    stored_file = await ingest_or_link_module_file(
        session=session,
        workspace_id=workspace_id,
        filename=filename or "evidencia.jpg",
        content_type=content_type,
        data=raw_bytes,
        module_key="tickets",
        context_group="obras",
        context_id=str(obra_id),
        context_label=obra.nome,
        target_route="/tkt/obras",
        caption=legenda_limpa or None,
        user_id=uploader_user_id,
        commit=False,
    )

    md5_hex = hashlib.md5(raw_bytes).hexdigest()
    sha256_hex = stored_file.checksum_sha256 or hashlib.sha256(raw_bytes).hexdigest()

    metro_val = metro
    if metro_val is not None:
        metro_val = (
            normalizar_potencia_dbm(metro_val)
            if secao_clean == "fusao"
            else round(abs(float(metro_val)), 2)
        )

    ev = RdoEvidencia(
        workspace_id=workspace_id,
        obra_id=obra_id,
        rdo_mensal_id=diario.rdo_mensal_id,
        rdo_diario_id=diario.id,
        stored_file_id=stored_file.id,
        prestador_profile_id=prestador_profile_id,
        arquivo_nome=stored_file.filename,
        arquivo_path_legado=stored_file.storage_path,
        hash_md5=md5_hex,
        checksum_sha256=sha256_hex,
        data_hora=f"{data_iso} {hora_clean}:00",
        data_msg=data_iso,
        hora_msg=hora_clean,
        remetente="Upload RDO",
        mensagem=legenda_limpa,
        tamanho_bytes=len(raw_bytes),
        excluida=False,
        elemento=elem_final,
        nome_elemento=nome_elem_final,
        lote=lote_final,
        funcao_bobina=(funcao_bobina or "").strip() or None,
        metro=metro_val,
        qtd_fusoes=int(qtd_fusoes) if (qtd_fusoes is not None and int(qtd_fusoes) >= 0) else None,
        incluir_relatorio=bool(incluir_relatorio),
        secao=secao_clean,
        origem=origem,
        legenda_manual=bool(legenda_limpa),
    )
    session.add(ev)
    await session.flush()
    await vincular_foto_bobina(session, workspace_id, ev)
    await session.flush()
    avisos = (
        await sincronizar_trechos(session, workspace_id, obra, [chave_trecho(ev)]) if atualizar_trecho else []
    )

    liberou_reprovado = False
    if eh_evidencia_fusao(secao_clean, elem_final) and cod_alvo:
        res_sync = await garantir_elemento_mesa_e_fusoes(
            session,
            workspace_id,
            obra_id,
            cod_alvo,
            elemento_ev=elem_final,
            secao=secao_clean,
            qtd_fusoes=ev.qtd_fusoes,
            atualizar_qtd_fusoes=(qtd_fusoes is not None),
            foto_ativa=bool(incluir_relatorio),
            data_foto=data_iso,
            foto_obj=ev,
        )
        liberou_reprovado = bool(res_sync.get("liberado_de_reprovado"))
        if res_sync.get("qtd_fusoes") != ev.qtd_fusoes:
            ev.qtd_fusoes = res_sync["qtd_fusoes"]

    await session.flush()

    if eh_evidencia_fusao(secao_clean, elem_final) or ev.qtd_fusoes or liberou_reprovado:
        await recalcular_fusoes_dias_do_elemento(
            session,
            workspace_id,
            obra_id,
            cod_alvo,
            datas_extras=[data_iso],
            restaurar_no_rdo=liberou_reprovado,
        )

    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)
    bobinas = await carregar_dados_bobina(session, workspace_id, obra_id, [ev])
    item = serialize_evidencia_item(
        ev, pessoas_map=pessoas_map, stored_code=stored_file.code, bobina=bobinas.get(ev.id)
    )
    item["liberado_de_reprovado"] = liberou_reprovado
    item["avisos"] = avisos
    return item


async def atualizar_evidencia(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    evidencia_id: uuid.UUID,
    *,
    payload: dict[str, Any],
    fields_set: set[str],
) -> dict[str, Any]:
    """Atualiza metadados, inclusão no relatório, data ou exclusão lógica de uma evidência."""
    ev = (
        await session.execute(
            select(RdoEvidencia).where(
                RdoEvidencia.id == evidencia_id,
                RdoEvidencia.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if ev is None:
        raise NotFoundException(message="Evidência não encontrada.")

    obra = await _ensure_obra(session, workspace_id, ev.obra_id)
    cod_antigo = normalizar_codigo_elemento_mesa_canonico(
        (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
    )
    data_antiga = normalizar_data_iso_curta(ev.data_msg)
    qtd_antiga = ev.qtd_fusoes
    trecho_antigo = chave_trecho(ev)

    novo_secao = ev.secao or "lancamento"
    if "secao" in fields_set and payload.get("secao"):
        novo_secao = str(payload["secao"]).strip().lower()

    novo_elemento = ev.elemento
    if "elemento" in fields_set:
        novo_elemento = (str(payload.get("elemento") or "").strip()) or None
        if novo_elemento and "secao" not in fields_set:
            novo_secao = (
                "fusao"
                if any(novo_elemento.startswith(p) for p in ELEMENTOS_FUSAO_PREFIXOS)
                else "lancamento"
            )

    novo_nome = ev.nome_elemento
    novo_lote = ev.lote
    if "nome_elemento" in fields_set:
        raw_ne = str(payload.get("nome_elemento") or "").strip()
        novo_nome = normalizar_codigo_elemento_pop(raw_ne) if raw_ne else None
        if eh_evidencia_fusao(novo_secao, novo_elemento) and novo_nome and "lote" not in fields_set:
            novo_lote = novo_nome
    if "lote" in fields_set:
        raw_lt = str(payload.get("lote") or "").strip()
        novo_lote = raw_lt or None
        if eh_evidencia_fusao(novo_secao, novo_elemento) and novo_lote and not novo_nome:
            novo_nome = normalizar_codigo_elemento_pop(novo_lote)

    nova_data = data_antiga
    if "data_msg" in fields_set and payload.get("data_msg"):
        nova_data = (
            normalizar_data_iso_estrita(str(payload["data_msg"]), campo="data_msg", obrigatorio=True)
            or data_antiga
        )

    novo_incluir = bool(ev.incluir_relatorio)
    if "incluir_relatorio" in fields_set and payload.get("incluir_relatorio") is not None:
        novo_incluir = bool(payload["incluir_relatorio"])

    novo_excluida = bool(ev.excluida)
    if "excluida" in fields_set and payload.get("excluida") is not None:
        novo_excluida = bool(payload["excluida"])

    cod_alvo = (novo_nome or "").strip() or (novo_lote or "").strip()

    # Regra estrita v1.0.59: qualquer tentativa de incluir foto <= data_corte em elemento reprovado -> HTTP 400
    if (
        novo_incluir
        and not novo_excluida
        and eh_evidencia_fusao(novo_secao, novo_elemento)
        and cod_alvo
    ):
        bloqueada, data_corte, elem_rep = await verificar_foto_bloqueada_por_reprovacao(
            session, ev.obra_id, cod_alvo, nova_data
        )
        if bloqueada:
            cod_lbl = elem_rep.codigo if elem_rep is not None else cod_alvo
            raise AppException(
                message=formatar_mensagem_bloqueio_reprovacao(cod_lbl, data_corte),
                status_code=400,
                code="FOTO_BLOQUEADA_REPROVACAO",
            )

    ev.secao = novo_secao
    ev.elemento = novo_elemento
    ev.nome_elemento = novo_nome
    ev.lote = novo_lote
    ev.incluir_relatorio = novo_incluir
    ev.excluida = novo_excluida
    if novo_excluida and not ev.excluida_em:
        ev.excluida_em = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S")
    elif not novo_excluida:
        ev.excluida_em = None

    if "funcao_bobina" in fields_set:
        ev.funcao_bobina = str(payload.get("funcao_bobina") or "").strip() or None
    if "metro" in fields_set:
        m_raw = payload.get("metro")
        if m_raw is None:
            ev.metro = None
        elif eh_evidencia_fusao(novo_secao, novo_elemento):
            ev.metro = normalizar_potencia_dbm(float(m_raw))
        else:
            ev.metro = round(abs(float(m_raw)), 2)
    if "qtd_fusoes" in fields_set:
        qf_raw = payload.get("qtd_fusoes")
        ev.qtd_fusoes = int(qf_raw) if (qf_raw is not None and int(qf_raw) >= 0) else None
    if "mensagem" in fields_set:
        ev.mensagem = normalizar_codigo_elemento_pop(str(payload.get("mensagem") or "").strip())
        ev.legenda_manual = True
    if "prestador_profile_id" in fields_set:
        ev.prestador_profile_id = payload.get("prestador_profile_id")
    if "posicao" in fields_set:
        ev.posicao = payload.get("posicao")
    if "hora_msg" in fields_set and payload.get("hora_msg"):
        ev.hora_msg = str(payload["hora_msg"]).strip()[:8]
    if "data_msg" in fields_set and nova_data and nova_data != data_antiga:
        diario_dest = await _get_or_create_diario_para_data(session, workspace_id, obra, nova_data)
        ev.data_msg = nova_data
        ev.rdo_mensal_id = diario_dest.rdo_mensal_id
        ev.rdo_diario_id = diario_dest.id
        ev.data_manual = True
    if "secao" in fields_set or "elemento" in fields_set:
        ev.auto_classificada = False

    await session.flush()
    if fields_set & CAMPOS_BOBINA:
        await vincular_foto_bobina(session, workspace_id, ev, tipo_cabo_id=payload.get("tipo_cabo_id"))
        await session.flush()
    avisos = (
        await sincronizar_trechos(session, workspace_id, obra, [trecho_antigo, chave_trecho(ev)])
        if fields_set & CAMPOS_TRECHO
        else []
    )

    cod_novo = normalizar_codigo_elemento_mesa_canonico(cod_alvo)
    liberou_reprovado = False
    if not ev.excluida and eh_evidencia_fusao(ev.secao, ev.elemento) and cod_novo:
        atualizar_qtd = (
            cod_novo == cod_antigo
            and "qtd_fusoes" in fields_set
            and ev.qtd_fusoes != qtd_antiga
        )
        res_sync = await garantir_elemento_mesa_e_fusoes(
            session,
            workspace_id,
            ev.obra_id,
            cod_novo,
            elemento_ev=ev.elemento or "",
            secao=ev.secao or "fusao",
            qtd_fusoes=ev.qtd_fusoes,
            atualizar_qtd_fusoes=atualizar_qtd,
            foto_ativa=bool(ev.incluir_relatorio),
            data_foto=ev.data_msg,
            foto_obj=ev,
        )
        liberou_reprovado = bool(res_sync.get("liberado_de_reprovado"))
        if res_sync.get("qtd_fusoes") != ev.qtd_fusoes:
            ev.qtd_fusoes = res_sync["qtd_fusoes"]

    await session.flush()

    datas_recalc = [d for d in (data_antiga, normalizar_data_iso_curta(ev.data_msg)) if d]
    if cod_novo:
        await recalcular_fusoes_dias_do_elemento(
            session,
            workspace_id,
            ev.obra_id,
            cod_novo,
            datas_extras=datas_recalc,
            restaurar_no_rdo=liberou_reprovado,
        )
    if cod_antigo and cod_antigo != cod_novo:
        await recalcular_fusoes_dias_do_elemento(
            session,
            workspace_id,
            ev.obra_id,
            cod_antigo,
            datas_extras=datas_recalc,
        )

    pessoas_map = await _carregar_mapa_prestadores_workspace(session, workspace_id)
    stored_code = (
        await session.scalar(
            select(StoredFile.code).where(StoredFile.id == ev.stored_file_id)
        )
        if ev.stored_file_id
        else None
    )
    bobinas = await carregar_dados_bobina(session, workspace_id, ev.obra_id, [ev])
    item = serialize_evidencia_item(
        ev, pessoas_map=pessoas_map, stored_code=stored_code, bobina=bobinas.get(ev.id)
    )
    item["liberado_de_reprovado"] = liberou_reprovado
    item["avisos"] = avisos
    return item


async def atualizar_fotos_lote(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    ids: list[uuid.UUID],
    payload: dict[str, Any],
    fields_set: set[str],
) -> dict[str, Any]:
    """Atualiza lote de evidências aplicando regra estrita de data de corte da reprovação (v1.0.59)."""
    obra = await _ensure_obra(session, workspace_id, obra_id)
    if not ids:
        raise AppException(message="Informe ao menos um ID de evidência.", status_code=400)

    evs = list(
        (
            await session.execute(
                select(RdoEvidencia).where(
                    RdoEvidencia.workspace_id == workspace_id,
                    RdoEvidencia.obra_id == obra_id,
                    RdoEvidencia.id.in_(ids),
                )
            )
        )
        .scalars()
        .all()
    )
    if not evs:
        raise NotFoundException(message="Nenhuma evidência encontrada para os IDs informados.")

    alterar_secao = "secao" in fields_set and payload.get("secao") is not None
    secao_val = str(payload.get("secao") or "").strip().lower() if alterar_secao else None

    alterar_elemento = "elemento" in fields_set
    elem_val = (str(payload.get("elemento") or "").strip() or None) if alterar_elemento else None
    if elem_val and not alterar_secao:
        secao_val = (
            "fusao"
            if any(elem_val.startswith(p) for p in ELEMENTOS_FUSAO_PREFIXOS)
            else "lancamento"
        )
        alterar_secao = True

    alterar_relatorio = "incluir_relatorio" in fields_set and payload.get("incluir_relatorio") is not None
    rel_val = bool(payload["incluir_relatorio"]) if alterar_relatorio else None

    alterar_excluida = "excluida" in fields_set and payload.get("excluida") is not None
    excl_val = bool(payload["excluida"]) if alterar_excluida else None

    alterar_prestador = "prestador_profile_id" in fields_set
    prest_val = payload.get("prestador_profile_id")

    alterar_nome = "nome_elemento" in fields_set
    nome_val = (
        normalizar_codigo_elemento_pop(str(payload.get("nome_elemento") or "").strip()) or None
        if alterar_nome
        else None
    )

    # Pré-validação atômica da regra de data de corte ANTES de qualquer mutação
    if alterar_relatorio and rel_val is True:
        for ev in evs:
            if (excl_val is True) or (not alterar_excluida and ev.excluida):
                continue
            sec_ef = secao_val if alterar_secao else ev.secao
            el_ef = elem_val if alterar_elemento else ev.elemento
            cod_ef = (
                nome_val
                if alterar_nome
                else ((ev.nome_elemento or "").strip() or (ev.lote or "").strip())
            )
            if cod_ef and eh_evidencia_fusao(sec_ef, el_ef):
                bloqueada, data_corte, elem_rep = await verificar_foto_bloqueada_por_reprovacao(
                    session, obra_id, cod_ef, ev.data_msg
                )
                if bloqueada:
                    cod_lbl = elem_rep.codigo if elem_rep is not None else cod_ef
                    raise AppException(
                        message=formatar_mensagem_bloqueio_reprovacao(cod_lbl, data_corte),
                        status_code=400,
                        code="FOTO_BLOQUEADA_REPROVACAO",
                    )

    datas_afetadas: set[str] = set()
    codigos_liberados: set[str] = set()
    codigos_afetados: set[str] = set()
    trechos_afetados: set[ChaveLote | None] = {chave_trecho(ev) for ev in evs}

    for ev in evs:
        if ev.data_msg:
            dt_s = normalizar_data_iso_curta(ev.data_msg)
            if dt_s:
                datas_afetadas.add(dt_s)
        if alterar_secao and secao_val:
            ev.secao = secao_val
        if alterar_elemento:
            ev.elemento = elem_val
        if alterar_secao or alterar_elemento:
            ev.auto_classificada = False
        if alterar_relatorio and rel_val is not None:
            ev.incluir_relatorio = rel_val
        if alterar_excluida and excl_val is not None:
            ev.excluida = excl_val
            ev.excluida_em = (
                datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S")
                if excl_val
                else None
            )
        if alterar_prestador:
            ev.prestador_profile_id = prest_val
        if alterar_nome:
            ev.nome_elemento = nome_val
            if eh_evidencia_fusao(ev.secao, ev.elemento) and nome_val:
                ev.lote = nome_val

        cod_ev = normalizar_codigo_elemento_mesa_canonico(
            (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
        )
        if cod_ev:
            codigos_afetados.add(cod_ev)

    await session.flush()
    avisos: list[str] = []
    if fields_set & CAMPOS_TRECHO:
        if alterar_secao or alterar_elemento:
            for ev in evs:
                await vincular_foto_bobina(session, workspace_id, ev)
            await session.flush()
        trechos_afetados |= {chave_trecho(ev) for ev in evs}
        avisos = await sincronizar_trechos(session, workspace_id, obra, trechos_afetados)

    if alterar_relatorio and rel_val is True:
        for ev in evs:
            if ev.excluida:
                continue
            cod_ev = (ev.nome_elemento or "").strip() or (ev.lote or "").strip()
            if cod_ev and eh_evidencia_fusao(ev.secao, ev.elemento):
                res_sync = await garantir_elemento_mesa_e_fusoes(
                    session,
                    workspace_id,
                    obra_id,
                    cod_ev,
                    elemento_ev=ev.elemento or "",
                    secao=ev.secao or "fusao",
                    qtd_fusoes=ev.qtd_fusoes,
                    atualizar_qtd_fusoes=False,
                    foto_ativa=True,
                    data_foto=ev.data_msg,
                    foto_obj=ev,
                )
                if res_sync.get("liberado_de_reprovado"):
                    codigos_liberados.add(normalizar_codigo_elemento_mesa_canonico(cod_ev))

    for cod_c in codigos_afetados:
        await recalcular_fusoes_dias_do_elemento(
            session,
            workspace_id,
            obra_id,
            cod_c,
            datas_extras=datas_afetadas,
            restaurar_no_rdo=(cod_c in codigos_liberados),
        )

    return {
        "sucesso": True,
        "total_atualizadas": len(evs),
        "liberados_de_reprovado": sorted(codigos_liberados),
        "avisos": avisos,
    }


async def auto_organizar_fotos_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    data: str | None = None,
    rdo_mensal_id: uuid.UUID | None = None,
    secao: str | None = "fusao",
) -> dict[str, Any]:
    """Reordena fotos por hierarquia CEOLR -> CEOSP -> CTO -> Outros preservando integralmente nomes com `/`."""
    await _ensure_obra(session, workspace_id, obra_id)

    stmt = select(RdoEvidencia).where(
        RdoEvidencia.workspace_id == workspace_id,
        RdoEvidencia.obra_id == obra_id,
        RdoEvidencia.excluida.is_(False),
    )
    if data and data.strip():
        dt_norm = normalizar_data_iso_estrita(data, campo="data", obrigatorio=True)
        stmt = stmt.where(RdoEvidencia.data_msg == dt_norm)
    if rdo_mensal_id is not None:
        stmt = stmt.where(RdoEvidencia.rdo_mensal_id == rdo_mensal_id)
    if secao and secao.strip().lower() in ("fusao", "lancamento"):
        stmt = stmt.where(RdoEvidencia.secao == secao.strip().lower())

    evs = list((await session.execute(stmt)).scalars().all())
    if not evs:
        return {"sucesso": True, "total_reordenadas": 0, "ordem": []}

    # Agrupar por data_msg para ordenar dentro de cada dia
    por_dia: dict[str, list[RdoEvidencia]] = defaultdict(list)
    for ev in evs:
        por_dia[normalizar_data_iso_curta(ev.data_msg) or "0000-00-00"].append(ev)

    ordem_final: list[dict[str, Any]] = []
    total_reordenadas = 0

    for dt_k in sorted(por_dia.keys()):
        lista_dia = por_dia[dt_k]

        def _sort_key(ev_item: RdoEvidencia) -> tuple[int, list[tuple[int, int | str]], str, str]:
            # Preserva nome completo com `/` (ex.: POP01-FH01-SP01/LR01) sem split/truncamento!
            nome_raw = (ev_item.nome_elemento or "").strip() or (ev_item.lote or "").strip()
            el_hint = f"{ev_item.elemento or ''} {nome_raw}".strip()
            grp, partes = chave_ordenacao_elemento_fusao(el_hint)
            return (grp, partes, ev_item.hora_msg or "", str(ev_item.id))

        lista_dia.sort(key=_sort_key)
        for pos_idx, ev_item in enumerate(lista_dia, start=1):
            ev_item.posicao = pos_idx
            total_reordenadas += 1
            ordem_final.append(
                {
                    "id": ev_item.id,
                    "posicao": pos_idx,
                    "data_msg": ev_item.data_msg,
                    "elemento": ev_item.elemento,
                    "nome_elemento": ev_item.nome_elemento,
                }
            )

    await session.flush()
    return {
        "sucesso": True,
        "total_reordenadas": total_reordenadas,
        "ordem": ordem_final,
    }


def classificar_grupo_tipo_evidencia(elemento: str | None) -> str:
    """Mapeia o campo `elemento` de uma evidência para um dos 8 grupos base do relatório."""
    el = (elemento or "").strip()
    if not el:
        return "__sem_classificacao__"
    el_up = el.upper()
    if el_up.startswith("BOBINA"):
        return "__bobinas__"
    if el_up.startswith("CEOLR"):
        return "CEOLR"
    if el_up.startswith("CEOSP"):
        return "CEOSP"
    if el_up.startswith("CTO"):
        return "CTO"
    if el_up.startswith("DIO"):
        return "DIO"
    if "RESERVA" in el_up:
        return "Reserva Técnica"
    if "CORDOALHA" in el_up:
        return "Cordoalha"
    return el


def evidencia_corresponde_filtros_tipo(
    elemento: str | None,
    *,
    grupos_tipo: list[str] | None = None,
    subtipos: list[str] | None = None,
    elementos_legado: list[str] | None = None,
) -> bool:
    """Avalia filtros em 2 níveis (grupos base e subtipos) + retrocompatibilidade `elementos`."""
    el_ev = (elemento or "").strip()
    grupo_ev = classificar_grupo_tipo_evidencia(el_ev)

    tokens: list[str] = []
    for seq in (grupos_tipo, subtipos, elementos_legado):
        if seq:
            for item in seq:
                for p in str(item).split(","):
                    if p.strip():
                        tokens.append(p.strip())
    if not tokens:
        return True

    for tok in tokens:
        if tok == "__bobinas__" and (el_ev.upper().startswith("BOBINA") or grupo_ev == "__bobinas__"):
            return True
        if tok == "__sem_classificacao__" and not el_ev:
            return True
        if tok in ("CTO", "CEOLR", "CEOSP", "DIO", "Cordoalha", "Reserva Técnica"):
            if grupo_ev == tok or el_ev.upper().startswith(tok.upper()):
                return True
        if el_ev.lower() == tok.lower():
            return True
    return False


async def reordenar_fotos_obra(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    evidencia_ids: list[uuid.UUID],
) -> dict[str, Any]:
    """Atualiza `posicao = 1..N` in-place seguindo a ordem enviada para evidências da obra."""
    await _ensure_obra(session, workspace_id, obra_id)
    if not evidencia_ids:
        return {"sucesso": True, "total_reordenadas": 0, "ordem": []}

    unique_ids: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for eid in evidencia_ids:
        if eid not in seen:
            seen.add(eid)
            unique_ids.append(eid)

    rows = (
        await session.execute(
            select(RdoEvidencia).where(
                RdoEvidencia.workspace_id == workspace_id,
                RdoEvidencia.obra_id == obra_id,
                RdoEvidencia.id.in_(unique_ids),
            )
        )
    ).scalars().all()
    by_id = {ev.id: ev for ev in rows}

    ordem: list[dict[str, Any]] = []
    pos = 1
    for eid in unique_ids:
        ev = by_id.get(eid)
        if ev is None:
            continue
        ev.posicao = pos
        ordem.append({"id": ev.id, "posicao": pos})
        pos += 1

    await session.flush()
    return {
        "sucesso": True,
        "total_reordenadas": len(ordem),
        "ordem": ordem,
    }


async def previa_relatorio_fotografico(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    obra_id: uuid.UUID,
    *,
    modo_periodo: str = "mes",
    ano: int | None = None,
    mes: int | None = None,
    rdo_mensal_id: uuid.UUID | None = None,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    prestador_id: str | None = None,
    secao: str | None = None,
    grupos_tipo: list[str] | None = None,
    subtipos: list[str] | None = None,
    elementos: list[str] | None = None,
    incluir_ocultas: bool = False,
) -> dict[str, Any]:
    """Calcula contagem e distribuição em 2 níveis do Relatório Fotográfico antes da geração do PDF."""
    await _ensure_obra(session, workspace_id, obra_id)
    modo_prest, pid_sel = interpretar_filtro_prestador(prestador_id)
    d_ini = normalizar_data_iso_estrita(data_inicio, campo="data_inicio", obrigatorio=False)
    d_fim = normalizar_data_iso_estrita(data_fim, campo="data_fim", obrigatorio=False)
    if d_ini and d_fim and d_ini > d_fim:
        raise AppException(
            message="A data final não pode ser anterior à data inicial.",
            status_code=400,
        )

    modo_norm = (modo_periodo or "mes").strip().lower()
    mes_prefix: str | None = None
    if modo_norm == "mes" and not (d_ini or d_fim) and rdo_mensal_id is None and ano and mes:
        mes_prefix = f"{int(ano):04d}-{int(mes):02d}"

    stmt = select(RdoEvidencia).where(
        RdoEvidencia.workspace_id == workspace_id,
        RdoEvidencia.obra_id == obra_id,
        RdoEvidencia.excluida.is_(False),
    )
    if not incluir_ocultas:
        stmt = stmt.where(RdoEvidencia.incluir_relatorio.is_(True))
    if modo_norm == "mes" and rdo_mensal_id is not None and not (d_ini or d_fim):
        stmt = stmt.where(RdoEvidencia.rdo_mensal_id == rdo_mensal_id)
    if modo_prest == "sem_prestador":
        stmt = stmt.where(RdoEvidencia.prestador_profile_id.is_(None))
    elif modo_prest == "id" and pid_sel is not None:
        stmt = stmt.where(RdoEvidencia.prestador_profile_id == pid_sel)

    sec_norm = (secao or "").strip().lower()
    if sec_norm in ("fusao", "lancamento", "outros"):
        stmt = stmt.where(RdoEvidencia.secao == sec_norm)

    rows = list((await session.execute(stmt)).scalars().all())

    elementos_disponiveis_set: set[str] = set()
    por_secao: dict[str, int] = {}
    por_grupo: dict[str, int] = {}
    total_fotos = 0

    for ev in rows:
        dt_ev = normalizar_data_iso_curta(ev.data_msg)
        if mes_prefix and (not dt_ev or not dt_ev.startswith(mes_prefix)):
            continue
        if modo_norm in ("intervalo", "personalizado") or d_ini or d_fim:
            if d_ini and (not dt_ev or dt_ev < d_ini):
                continue
            if d_fim and (not dt_ev or dt_ev > d_fim):
                continue

        el_clean = (ev.elemento or "").strip()
        if el_clean:
            elementos_disponiveis_set.add(el_clean)

        if not evidencia_corresponde_filtros_tipo(
            ev.elemento,
            grupos_tipo=grupos_tipo,
            subtipos=subtipos,
            elementos_legado=elementos,
        ):
            continue

        total_fotos += 1
        sec_k = (ev.secao or "outros").strip().lower()
        por_secao[sec_k] = por_secao.get(sec_k, 0) + 1
        grp_k = classificar_grupo_tipo_evidencia(ev.elemento)
        por_grupo[grp_k] = por_grupo.get(grp_k, 0) + 1

    return {
        "total_fotos": total_fotos,
        "por_secao": por_secao,
        "por_grupo": por_grupo,
        "elementos_disponiveis": sorted(elementos_disponiveis_set),
    }
