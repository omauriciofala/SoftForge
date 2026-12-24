#!/usr/bin/env python3
"""Auditoria 1:1 de paridade RDO (SQLite produção mode=ro) vs SoftForge (PostgreSQL dev).

Verifica sem mutar o banco de produção nem o banco de desenvolvimento:
1. Contagem exata de todas as 30 tabelas de domínio (4 obras, 4 staff + 14 prestadores = 18 perfis,
   14 vínculos em PRESTADORES RDO, 0 prestadores em workspace_members).
2. Integridade de mídias (`stored_file_id` + amostra real no filesystem dentro do container
   `softforge-dev-api` como usuário `app` UID 10001 sem erro de permissão).
3. Comparação de métricas operacionais por obra:
   - MESA (`pendente` / `conciliado` / `aprovado` / `reprovado` / `faturado`)
   - Pendências abertas/resolvidas no histórico
   - Total de fusões únicas (`1.1`) via `obter_mapa_fusoes_unicas_obra`
   - Saldos CGM via `list_cgm_painel`
   - Totalizadores do `calcular_relatorio_financeiro_mesa` + quantidades LPU (`1.1`, `1.2`, `1.4`, `3.1`)
4. Smoke real dentro de `softforge-dev-api` sobre obra/dia real migrado:
   - Excel `.xlsx` via `exportar_diario_excel` (reaberto com `openpyxl`, `0` erros `#VALUE!`)
   - 4 PDFs em ReportLab (`gerar_pdf_relatorio_fotografico`, `gerar_pdf_mesa_servicos`,
     `gerar_pdf_mesa_recusados`, `gerar_pdf_relatorio_financeiro`) com cabeçalho `%PDF-` e > 1000 bytes
   - Leitura real de imagem via `fotos_service.obter_midia_evidencia(..., thumb=True)` (Pillow)

Uso:
  python3 /var/www/dev-sf.redepronta.com/tools/scripts/audit_rdo_parity.py
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import sqlite3
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_SQLITE_PATH = "/var/www/rdo.redepronta.com/data/rdo.db"
DEFAULT_WORKSPACE_SLUG = "rdp"
DEFAULT_CONTAINER = "softforge-dev-api"
DEFAULT_REPORT_PATH = "/tmp/rdo_parity_audit.json"

TABLE_PAIRS: tuple[tuple[str, str], ...] = (
    ("obras", "rdo_obras"),
    ("pessoa_obras", "rdo_pessoa_obras"),
    ("pessoa_obra_grupos", "rdo_pessoa_obra_grupos"),
    ("materiais_catalogo_mestre", "rdo_materiais_mestre"),
    ("materiais_catalogo", "rdo_materiais_grade"),
    ("servicos_catalogo_mestre", "rdo_servicos_mestre"),
    ("servicos_catalogo", "rdo_servicos_grade"),
    ("servicos_catalogo_materiais", "rdo_servicos_grade_materiais"),
    ("tipos_cabo", "rdo_tipos_cabo"),
    ("tipos_cabo_materiais", "rdo_tipos_cabo_materiais"),
    ("lotes_cabo", "rdo_lotes_cabo"),
    ("kits_elementos_fusao", "rdo_kits_fusao"),
    ("kits_elementos_fusao_materiais", "rdo_kits_fusao_materiais"),
    ("kits_elementos_fusao_servicos", "rdo_kits_fusao_servicos"),
    ("kits_lancamento", "rdo_kits_lancamento"),
    ("kits_lancamento_materiais", "rdo_kits_lancamento_materiais"),
    ("kits_lancamento_servicos", "rdo_kits_lancamento_servicos"),
    ("projeto_elementos", "rdo_projeto_elementos"),
    ("projeto_elementos_historico", "rdo_projeto_elementos_historico"),
    ("rdo_mensais", "rdo_mensais"),
    ("rdo_diarios", "rdo_diarios"),
    ("rdo_valores", "rdo_valores"),
    ("rdo_trechos", "rdo_trechos"),
    ("painel_itens", "rdo_painel_itens"),
    ("documentos_fiscais", "rdo_documentos_fiscais"),
    ("movimentacoes_materiais", "rdo_movimentacoes_materiais"),
    ("whatsapp_importacoes", "rdo_whatsapp_importacoes"),
    ("whatsapp_evidencias", "rdo_evidencias"),
)

_TRAVESSOES_RE = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")
_STATUS_CONF_VALIDOS = frozenset({"conciliado", "aprovado", "reprovado", "faturado"})


def _normalizar_codigo_elemento_pop(texto: str) -> str:
    if not texto:
        return texto
    s_base = _TRAVESSOES_RE.sub("-", texto)
    u = s_base.upper()
    if not any(
        k in u
        for k in (
            "POP",
            "P0P",
            "FHO",
            "SPO",
            "CEOSP",
            "CEOLR",
            "RO1",
            "RO2",
            "RO3",
            "RO4",
            "CO1",
            "CO2",
            "CO3",
            "CO4",
            "CO5",
            "CO6",
            "CO7",
            "CO8",
            "CO9",
            "PO0",
            "PO3",
            "PO4",
        )
    ):
        return s_base

    s = s_base
    s = re.sub(r"\bP0P(?=[0-9O])", "POP", s, flags=re.IGNORECASE)
    s = re.sub(r"^\s*<\s*(?=POP)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"(?<=[:\s])<\s*(?=POP)", "", s, flags=re.IGNORECASE)

    s = re.sub(
        r"\bPOP[O0]*[1T]?\s*[-.]?\s*(?:FH|EH)[O0H]*(\d+)(?=\s*[-.]|\b)",
        lambda m: f"POP01-FH{int(m.group(1)):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\bPOP([O0]*O[O0]*\d+)\b",
        lambda m: f"POP{int(m.group(1).upper().replace('O', '0')):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\bPOP\s+([O0]*\d+)(?=\s*[-.])",
        lambda m: f"POP{int(m.group(1).upper().replace('O', '0')):02d}",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"(POP\d+\s*[-.]\s*)FH\s*-\s*([O0]?\d+)", r"\1FH\2", s, flags=re.IGNORECASE)
    s = re.sub(r"-\s*P[O0]\s+(\d+)\s*-", r"-P0\1-", s, flags=re.IGNORECASE)
    s = re.sub(r"-(L\d+(?:\.\d+)?)\s+(P[O0]?\d+)(?=-)", r"-\2-\1", s, flags=re.IGNORECASE)
    s = re.sub(r"-(P[O0]?\d+)(L\d+[./]\d+)(R[O0]?\d+)", r"-\1-\2-\3", s, flags=re.IGNORECASE)
    s = re.sub(r"-(L\d+)/(\d+)(?=-)", r"-\1.\2", s, flags=re.IGNORECASE)
    s = re.sub(r"-(P[O0]?\d+)-1(\d\.\d)-(R[O0]?\d+)", r"-\1-L\2-\3", s, flags=re.IGNORECASE)
    s = re.sub(r"-(R[O0]?\d+)-0(\d{2})\b", r"-\1-C\2", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(\d+)COTS\b", r"\1CTOS", s, flags=re.IGNORECASE)
    s = re.sub(r"/(?:\s+)(?=LR\d)", "/", s, flags=re.IGNORECASE)

    def _fix_pop_token(match: re.Match[str]) -> str:
        tok = match.group(0).upper()
        tok = re.sub(r"\s*-\s*", "-", tok)
        tok = re.sub(
            r"\.(?=(?:FH|P[O0]?\d|L[O0]?\d|R[O0]?\d|C[O0]?\d|CEO|CTO|DIO|SP[O0]?\d|LR[O0]?\d))",
            "-",
            tok,
        )
        parts = tok.split("-")
        fixed_parts: list[str] = []
        for p in parts:
            subparts = p.split("/")
            fixed_sub: list[str] = []
            for sp in subparts:
                m_seg = re.match(
                    r"^(POP|CEOSP|CEOLR|CEO|CTO|DIO|FH|SP|LR|P|L|R|C|B)([0-9O.]+)$",
                    sp,
                )
                if m_seg:
                    pref, num = m_seg.group(1), m_seg.group(2).replace("O", "0")
                    if re.match(r"^0+\d{2}$", num):
                        num = num[-2:]
                    if pref in ("POP", "FH", "P", "R", "C", "SP") and re.match(r"^\d$", num):
                        num = f"0{num}"
                    if pref == "L":
                        num = re.sub(r"^0+(\d+\.\d+)$", r"\1", num)
                    sp = f"{pref}{num}"
                fixed_sub.append(sp)
            fixed_parts.append("/".join(fixed_sub))
        return "-".join(fixed_parts)

    s = re.sub(
        r"POP[0-9O]+(?:\s*[-.]\s*(?:FH|P|L|R|C|CEO|CTO|DIO|SP|LR|B)[A-Za-z0-9./]*)+",
        _fix_pop_token,
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\b(POP|FH|SP|CEO|CTO|DIO)O+(\d+)\b",
        lambda m: f"{m.group(1).upper()}{int(m.group(2)):02d}",
        s,
        flags=re.IGNORECASE,
    )
    return s


def _normalizar_codigo_mesa(codigo: str | None) -> str:
    if not codigo:
        return ""
    s = _TRAVESSOES_RE.sub("-", str(codigo))
    s = re.sub(r"[\t,;]+", "", s).strip()
    if not s:
        return ""
    return (_normalizar_codigo_elemento_pop(s) or "").strip().upper()


def _eh_evidencia_fusao(secao: str | None, elemento: str | None) -> bool:
    sec = (secao or "").strip().lower()
    if sec == "lancamento":
        return False
    if sec == "fusao":
        return True
    el = (elemento or "").strip().upper()
    return (
        el.startswith("CTO")
        or el.startswith("CEO")
        or el.startswith("DIO")
        or el.startswith("CAIXA DE EMENDA")
        or el.startswith("FUS")
    )


def _calcular_status_efetivo(conciliado: bool, status_conferencia: str | None) -> str:
    st = (status_conferencia or "").strip().lower()
    if st == "reprovado":
        return "reprovado"
    if not conciliado:
        return "pendente"
    return st if st in _STATUS_CONF_VALIDOS else "conciliado"


def collect_sqlite_baseline(sqlite_path: Path) -> dict[str, Any]:
    """Lê o banco SQLite de produção estritamente em `mode=ro` e calcula baseline completo."""
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite não encontrado: {sqlite_path}")

    uri = f"file:{sqlite_path}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        cur = con.cursor()
        counts: dict[str, int] = {
            "usuarios": int(cur.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]),
            "pessoas": int(cur.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]),
        }
        for src_tbl, _ in TABLE_PAIRS:
            counts[src_tbl] = int(cur.execute(f'SELECT COUNT(*) FROM "{src_tbl}"').fetchone()[0])

        obras_baseline: dict[int, dict[str, Any]] = {}
        for o in cur.execute("SELECT id, nome FROM obras ORDER BY id ASC").fetchall():
            oid = int(o["id"])

            # 1. MESA elementos (pendente/conciliado/aprovado/reprovado/faturado)
            evs = cur.execute(
                """
                SELECT data_msg, secao, elemento, nome_elemento, lote, qtd_fusoes, incluir_relatorio
                FROM whatsapp_evidencias
                WHERE obra_id = ? AND COALESCE(excluida, 0) = 0
                """,
                (oid,),
            ).fetchall()
            ativas_cods: set[str] = set()
            for ev in evs:
                raw_code = (ev["nome_elemento"] or "").strip() or (ev["lote"] or "").strip()
                ck = _normalizar_codigo_mesa(raw_code)
                if ck and bool(ev["incluir_relatorio"]):
                    ativas_cods.add(ck)

            pe_rows = cur.execute(
                """
                SELECT id, codigo, qtd_fusoes, status_conferencia
                FROM projeto_elementos
                WHERE obra_id = ?
                """,
                (oid,),
            ).fetchall()

            mesa_qtd: dict[str, int | None] = {}
            reprovados_cods: set[str] = set()
            mesa_counts = {
                "total_projeto": len(pe_rows),
                "total_pendentes": 0,
                "total_conciliados": 0,
                "total_aprovados": 0,
                "total_reprovados": 0,
                "total_faturados": 0,
            }
            pe_status_by_id: dict[int, str] = {}
            for pe in pe_rows:
                ck = _normalizar_codigo_mesa(pe["codigo"])
                st_conf = (pe["status_conferencia"] or "").strip().lower()
                pe_status_by_id[int(pe["id"])] = st_conf
                if ck:
                    mesa_qtd[ck] = int(pe["qtd_fusoes"]) if pe["qtd_fusoes"] is not None else None
                    if st_conf == "reprovado":
                        reprovados_cods.add(ck)
                conc = ck in ativas_cods if ck else False
                eff = _calcular_status_efetivo(conc, st_conf)
                if eff == "pendente":
                    mesa_counts["total_pendentes"] += 1
                elif eff == "reprovado":
                    mesa_counts["total_reprovados"] += 1
                elif eff == "aprovado":
                    mesa_counts["total_aprovados"] += 1
                    mesa_counts["total_conciliados"] += 1
                elif eff == "faturado":
                    mesa_counts["total_faturados"] += 1
                    mesa_counts["total_conciliados"] += 1
                else:
                    mesa_counts["total_conciliados"] += 1

            # 2. Pendências no histórico
            hist_rows = cur.execute(
                """
                SELECT id, projeto_elemento_id, criado_em, created_at
                FROM projeto_elementos_historico
                WHERE obra_id = ? AND acao = 'reprovado'
                ORDER BY COALESCE(created_at, criado_em) DESC, id DESC
                """,
                (oid,),
            ).fetchall()
            ultimo_por_el: dict[int, int] = {}
            for h in hist_rows:
                pe_id = int(h["projeto_elemento_id"])
                if pe_id not in ultimo_por_el:
                    ultimo_por_el[pe_id] = int(h["id"])
            pend_abertas = 0
            pend_resolvidas = 0
            for h in hist_rows:
                pe_id = int(h["projeto_elemento_id"])
                if int(h["id"]) == ultimo_por_el.get(pe_id) and pe_status_by_id.get(pe_id) == "reprovado":
                    pend_abertas += 1
                else:
                    pend_resolvidas += 1

            # 3. Fusões únicas (1.1)
            grupos: dict[str, int] = {}
            orfas_total = 0.0
            for ev in evs:
                if not bool(ev["incluir_relatorio"]):
                    continue
                if not _eh_evidencia_fusao(ev["secao"], ev["elemento"]):
                    continue
                data_iso = str(ev["data_msg"] or "").strip()[:10]
                raw_cod = (ev["nome_elemento"] or "").strip() or (ev["lote"] or "").strip()
                ck = _normalizar_codigo_mesa(raw_cod)
                if ck and ck in reprovados_cods:
                    continue
                q_ev = int(ev["qtd_fusoes"] or 0)
                if not ck:
                    if data_iso and q_ev > 0:
                        orfas_total += float(q_ev)
                    continue
                if ck not in grupos or q_ev > grupos[ck]:
                    grupos[ck] = q_ev

            total_fusoes_elementos = sum(
                int(mesa_qtd[ck]) if (ck in mesa_qtd and mesa_qtd[ck] is not None) else int(max_f)
                for ck, max_f in grupos.items()
            )
            rdo_val_1_1 = float(
                cur.execute(
                    """
                    SELECT COALESCE(SUM(rv.quantidade), 0.0)
                    FROM rdo_valores rv
                    JOIN rdo_diarios rd ON rd.id = rv.rdo_diario_id
                    WHERE rd.obra_id = ? AND rv.secao = 'fusao_servico' AND TRIM(rv.codigo) = '1.1'
                    """,
                    (oid,),
                ).fetchone()[0]
                or 0.0
            )

            # 4. Saldos CGM
            aplicados_rows = cur.execute(
                """
                SELECT UPPER(TRIM(rv.codigo)) AS sap, COALESCE(SUM(rv.quantidade), 0.0) AS tot
                FROM rdo_valores rv
                JOIN rdo_diarios rd ON rd.id = rv.rdo_diario_id
                WHERE rd.obra_id = ?
                  AND rv.secao IN ('lancamento_material', 'fusao_material')
                  AND rv.codigo IS NOT NULL AND TRIM(rv.codigo) != ''
                GROUP BY UPPER(TRIM(rv.codigo))
                """,
                (oid,),
            ).fetchall()
            aplicados_map = {str(r["sap"]): float(r["tot"] or 0.0) for r in aplicados_rows}

            pi_rows = cur.execute(
                """
                SELECT codigo_sap, orcado, e1, e2, e3, e4, t_sai1, t_sai2, t_ent1, t_ent2, dev
                FROM painel_itens
                WHERE obra_id = ?
                """,
                (oid,),
            ).fetchall()
            cgm_orcado = 0.0
            cgm_etotal = 0.0
            cgm_aplicado = 0.0
            cgm_saldo = 0.0
            cgm_deficitarios = 0
            cgm_saldos_por_sap: dict[str, float] = defaultdict(float)
            for it in pi_rows:
                sap = str(it["codigo_sap"] or "").strip().upper()
                etot = (
                    float(it["e1"] or 0.0)
                    + float(it["e2"] or 0.0)
                    + float(it["e3"] or 0.0)
                    + float(it["e4"] or 0.0)
                )
                apl = float(aplicados_map.get(sap, 0.0))
                saldo = (
                    etot
                    + float(it["t_ent1"] or 0.0)
                    + float(it["t_ent2"] or 0.0)
                ) - (
                    float(it["t_sai1"] or 0.0)
                    + float(it["t_sai2"] or 0.0)
                    + float(it["dev"] or 0.0)
                    + apl
                )
                cgm_orcado += float(it["orcado"] or 0.0)
                cgm_etotal += etot
                cgm_aplicado += apl
                cgm_saldo += saldo
                if saldo < 0.0:
                    cgm_deficitarios += 1
                cgm_saldos_por_sap[sap] += saldo

            # 5. LPU totais (1.1, 1.2, 1.4, 3.1) em rdo_valores para cross-check financeiro
            lpu_rows = cur.execute(
                """
                SELECT rv.secao, TRIM(rv.codigo) AS lpu, COALESCE(SUM(rv.quantidade), 0.0) AS tot
                FROM rdo_valores rv
                JOIN rdo_diarios rd ON rd.id = rv.rdo_diario_id
                WHERE rd.obra_id = ?
                  AND rv.secao IN ('fusao_servico', 'lancamento_servico')
                  AND TRIM(rv.codigo) IN ('1.1', '1.2', '1.4', '3.1')
                GROUP BY rv.secao, TRIM(rv.codigo)
                """,
                (oid,),
            ).fetchall()
            lpu_totals: dict[str, float] = {}
            for lr in lpu_rows:
                lpu_totals[f"{lr['secao']}:{lr['lpu']}"] = round(float(lr["tot"] or 0.0), 4)

            obras_baseline[oid] = {
                "legacy_obra_id": oid,
                "obra_nome": str(o["nome"] or ""),
                "mesa": mesa_counts,
                "pendencias_historico": {
                    "total": len(hist_rows),
                    "total_abertas": pend_abertas,
                    "total_resolvidas": pend_resolvidas,
                },
                "fusoes_unicas_1_1": {
                    "elementos_count": len(grupos),
                    "total_fusoes_elementos": total_fusoes_elementos,
                    "total_fusoes_orfas": round(orfas_total, 2),
                    "total_fusoes_geral": round(total_fusoes_elementos + orfas_total, 2),
                    "reprovados_count": len(reprovados_cods),
                    "rdo_valores_1_1_sum": round(rdo_val_1_1, 4),
                },
                "cgm_painel": {
                    "total_itens": len(pi_rows),
                    "deficitarios": cgm_deficitarios,
                    "soma_orcado": round(cgm_orcado, 4),
                    "soma_e_total": round(cgm_etotal, 4),
                    "soma_aplicado": round(cgm_aplicado, 4),
                    "soma_saldo_atual": round(cgm_saldo, 4),
                    "saldos_por_sap": {k: round(v, 4) for k, v in cgm_saldos_por_sap.items()},
                },
                "lpu_totals": lpu_totals,
            }

        return {
            "sqlite_counts": counts,
            "obras": obras_baseline,
        }
    finally:
        con.close()


CONTAINER_AUDIT_CODE = r'''
import asyncio
import base64
import gzip
import io
import json
import os
import pwd
import sys
from collections import defaultdict
from pathlib import Path

import openpyxl
from PIL import Image as PILImage
from sqlalchemy import func, select, text

from src.core.database import AsyncSessionLocal
from src.slices.auth.models import User
from src.slices.pessoas.models import PessoasGroup, PessoasPersonGroupLink
from src.slices.rdo.calc_service import obter_mapa_fusoes_unicas_obra
from src.slices.rdo.cgm_service import list_cgm_painel
from src.slices.rdo.deps import RdoActorContext
from src.slices.rdo.excel_exporter import exportar_diario_excel
from src.slices.rdo.fotos_service import obter_midia_evidencia
from src.slices.rdo.mesa_service import (
    calcular_relatorio_financeiro_mesa,
    listar_elementos_mesa,
    listar_pendencias_mesa,
)
from src.slices.rdo.models import (
    RdoDiario,
    RdoEvidencia,
    RdoObra,
    RdoProjetoElementoHistorico,
    RdoUserProfile,
    RdoValor,
)
from src.slices.rdo.pdf_exporter import (
    gerar_pdf_mesa_recusados,
    gerar_pdf_mesa_servicos,
    gerar_pdf_relatorio_financeiro,
    gerar_pdf_relatorio_fotografico,
)
from src.slices.storage.core_io import get_local_storage_root
from src.slices.storage.models import StoredFile
from src.slices.workspaces.models import Workspace, WorkspaceMember


async def main_async(payload):
    ws_slug = payload["workspace_slug"]
    table_pairs = payload["table_pairs"]

    async with AsyncSessionLocal() as session:
        try:
            ws = (
                await session.execute(select(Workspace).where(Workspace.slug == ws_slug))
            ).scalar_one_or_none()
            if ws is None:
                raise RuntimeError(f"Workspace '{ws_slug}' não encontrado em softforge_dev.")

            # 1. Contagem das 30 tabelas + invariantes de perfis/grupo/Zero-Member
            pg_counts = {}
            for _, tgt_tbl in table_pairs:
                cnt = int(
                    (
                        await session.execute(
                            text(f"SELECT COUNT(*) FROM {tgt_tbl} WHERE workspace_id = :ws_id"),
                            {"ws_id": ws.id},
                        )
                    ).scalar_one()
                    or 0
                )
                pg_counts[tgt_tbl] = cnt

            total_profiles = int(
                (
                    await session.execute(
                        select(func.count(RdoUserProfile.id)).where(
                            RdoUserProfile.workspace_id == ws.id
                        )
                    )
                ).scalar_one()
                or 0
            )
            pg_counts["rdo_user_profiles"] = total_profiles

            staff_profiles = int(
                (
                    await session.execute(
                        select(func.count(RdoUserProfile.id)).where(
                            RdoUserProfile.workspace_id == ws.id,
                            RdoUserProfile.perfil != "prestador",
                        )
                    )
                ).scalar_one()
                or 0
            )
            prestador_profiles = int(
                (
                    await session.execute(
                        select(func.count(RdoUserProfile.id)).where(
                            RdoUserProfile.workspace_id == ws.id,
                            RdoUserProfile.perfil == "prestador",
                        )
                    )
                ).scalar_one()
                or 0
            )

            prestadores_group_links = int(
                (
                    await session.execute(
                        select(func.count(PessoasPersonGroupLink.id))
                        .join(PessoasGroup, PessoasGroup.id == PessoasPersonGroupLink.group_id)
                        .where(
                            PessoasPersonGroupLink.workspace_id == ws.id,
                            func.upper(PessoasGroup.name) == "PRESTADORES RDO",
                            PessoasGroup.is_trashed.is_(False),
                        )
                    )
                ).scalar_one()
                or 0
            )

            prestadores_in_wm = int(
                (
                    await session.execute(
                        select(func.count(RdoUserProfile.id))
                        .join(
                            WorkspaceMember,
                            (WorkspaceMember.workspace_id == RdoUserProfile.workspace_id)
                            & (WorkspaceMember.user_id == RdoUserProfile.user_id),
                        )
                        .where(
                            RdoUserProfile.workspace_id == ws.id,
                            RdoUserProfile.perfil == "prestador",
                        )
                    )
                ).scalar_one()
                or 0
            )

            # 2. Integridade de mídias + amostra real no filesystem como UID 10001
            total_ev = pg_counts["rdo_evidencias"]
            ev_with_sf = int(
                (
                    await session.execute(
                        select(func.count(RdoEvidencia.id)).where(
                            RdoEvidencia.workspace_id == ws.id,
                            RdoEvidencia.stored_file_id.is_not(None),
                        )
                    )
                ).scalar_one()
                or 0
            )
            distinct_sf = int(
                (
                    await session.execute(
                        select(func.count(func.distinct(RdoEvidencia.stored_file_id))).where(
                            RdoEvidencia.workspace_id == ws.id,
                            RdoEvidencia.stored_file_id.is_not(None),
                        )
                    )
                ).scalar_one()
                or 0
            )

            obras = list(
                (
                    await session.execute(
                        select(RdoObra)
                        .where(RdoObra.workspace_id == ws.id)
                        .order_by(RdoObra.legacy_id.asc(), RdoObra.nome.asc())
                    )
                )
                .scalars()
                .all()
            )

            uploads_root = get_local_storage_root()
            sample_rows = []
            for ob in obras:
                ob_evs = (
                    await session.execute(
                        select(RdoEvidencia.id, StoredFile.storage_path, StoredFile.file_size_bytes)
                        .join(StoredFile, StoredFile.id == RdoEvidencia.stored_file_id)
                        .where(
                            RdoEvidencia.workspace_id == ws.id,
                            RdoEvidencia.obra_id == ob.id,
                            RdoEvidencia.excluida.is_(False),
                        )
                        .order_by(RdoEvidencia.legacy_id.asc())
                        .limit(10)
                    )
                ).all()
                sample_rows.extend(ob_evs)

            uid_now = os.getuid()
            try:
                user_now = pwd.getpwuid(uid_now).pw_name
            except KeyError:
                user_now = str(uid_now)

            sample_readable_ok = 0
            sample_perm_errors = 0
            sample_missing = 0
            sample_size_mismatches = 0
            first_readable_ev_id = None

            for ev_id, st_path, expected_size in sample_rows:
                target = (uploads_root / str(st_path or "").lstrip("/")).resolve()
                if not target.is_relative_to(uploads_root) or not target.is_file():
                    sample_missing += 1
                    continue
                try:
                    with target.open("rb") as fh:
                        chunk = fh.read(4096)
                    if not chunk:
                        sample_size_mismatches += 1
                        continue
                    actual_size = target.stat().st_size
                    if expected_size and int(expected_size) > 0 and actual_size != int(expected_size):
                        sample_size_mismatches += 1
                    else:
                        sample_readable_ok += 1
                        if first_readable_ev_id is None:
                            first_readable_ev_id = ev_id
                except PermissionError:
                    sample_perm_errors += 1

            media_integrity = {
                "total_evidencias_postgres": total_ev,
                "evidencias_with_stored_file_id": ev_with_sf,
                "evidencias_without_stored_file_id": total_ev - ev_with_sf,
                "distinct_stored_files": distinct_sf,
                "uploads_root": str(uploads_root),
                "container_uid": uid_now,
                "container_user": user_now,
                "sample_size": len(sample_rows),
                "sample_readable_ok": sample_readable_ok,
                "sample_permission_errors": sample_perm_errors,
                "sample_missing_files": sample_missing,
                "sample_size_mismatches": sample_size_mismatches,
            }

            # 3. Métricas operacionais por obra via serviços reais SoftForge
            sf_obras = {}
            for ob in obras:
                leg_oid = int(ob.legacy_id or 0)
                mesa_res = await listar_elementos_mesa(session, ws.id, ob.id)
                mr = mesa_res["resumo"]

                pend_res = await listar_pendencias_mesa(session, ws.id, ob.id, status="TODAS")
                pr = pend_res["resumo"]

                fus_map = await obter_mapa_fusoes_unicas_obra(session, ob.id)
                fus_el_sum = sum(int(v["qtd_fusoes"]) for v in fus_map["por_elemento"].values())
                fus_orfas_sum = sum(float(v) for v in fus_map["orfas_por_dia"].values())

                rdo_val_1_1 = float(
                    (
                        await session.execute(
                            select(func.coalesce(func.sum(RdoValor.quantidade), 0.0))
                            .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
                            .where(
                                RdoDiario.obra_id == ob.id,
                                RdoValor.secao == "fusao_servico",
                                func.trim(RdoValor.codigo) == "1.1",
                            )
                        )
                    ).scalar_one()
                    or 0.0
                )

                cgm_items = await list_cgm_painel(session, ws.id, ob.id)
                cgm_saldos_por_sap = defaultdict(float)
                for it in cgm_items:
                    cgm_saldos_por_sap[it.codigo_sap] += float(it.saldo_atual)

                fin_res = await calcular_relatorio_financeiro_mesa(
                    session, ob.id, workspace_id=ws.id
                )
                fr = fin_res["resumo"]

                lpu_rows = (
                    await session.execute(
                        select(
                            RdoValor.secao,
                            func.trim(RdoValor.codigo),
                            func.coalesce(func.sum(RdoValor.quantidade), 0.0),
                        )
                        .join(RdoDiario, RdoDiario.id == RdoValor.rdo_diario_id)
                        .where(
                            RdoDiario.obra_id == ob.id,
                            RdoValor.secao.in_(("fusao_servico", "lancamento_servico")),
                            func.trim(RdoValor.codigo).in_(("1.1", "1.2", "1.4", "3.1")),
                        )
                        .group_by(RdoValor.secao, func.trim(RdoValor.codigo))
                    )
                ).all()
                lpu_totals = {
                    f"{sec}:{cod}": round(float(tot or 0.0), 4) for sec, cod, tot in lpu_rows
                }

                sf_obras[leg_oid] = {
                    "legacy_obra_id": leg_oid,
                    "obra_id": str(ob.id),
                    "obra_nome": ob.nome,
                    "mesa": {
                        "total_projeto": int(mr["total_projeto"]),
                        "total_pendentes": int(mr["total_pendentes"]),
                        "total_conciliados": int(mr["total_conciliados"]),
                        "total_aprovados": int(mr["total_aprovados"]),
                        "total_reprovados": int(mr["total_reprovados"]),
                        "total_faturados": int(mr["total_faturados"]),
                    },
                    "pendencias_historico": {
                        "total": int(pr["total"]),
                        "total_abertas": int(pr["total_abertas"]),
                        "total_resolvidas": int(pr["total_resolvidas"]),
                    },
                    "fusoes_unicas_1_1": {
                        "elementos_count": len(fus_map["por_elemento"]),
                        "total_fusoes_elementos": int(fus_el_sum),
                        "total_fusoes_orfas": round(fus_orfas_sum, 2),
                        "total_fusoes_geral": round(fus_el_sum + fus_orfas_sum, 2),
                        "reprovados_count": len(fus_map["reprovados"]),
                        "rdo_valores_1_1_sum": round(rdo_val_1_1, 4),
                    },
                    "cgm_painel": {
                        "total_itens": len(cgm_items),
                        "deficitarios": sum(1 for it in cgm_items if it.deficitario),
                        "soma_orcado": round(sum(float(it.orcado) for it in cgm_items), 4),
                        "soma_e_total": round(sum(float(it.e_total) for it in cgm_items), 4),
                        "soma_aplicado": round(sum(float(it.aplicado) for it in cgm_items), 4),
                        "soma_saldo_atual": round(sum(float(it.saldo_atual) for it in cgm_items), 4),
                        "saldos_por_sap": {k: round(v, 4) for k, v in cgm_saldos_por_sap.items()},
                    },
                    "relatorio_financeiro_mesa": {
                        "total_servicos": int(fr["total_servicos"]),
                        "dias_com_producao": int(fr["dias_com_producao"]),
                        "total_lancamentos": int(fr["total_lancamentos"]),
                        "total_geral_valor": round(float(fr["total_geral_valor"]), 2),
                        "prestadores_count": len(fin_res["resumo_por_prestador"]),
                        "resumo_por_servico": [
                            {
                                "tipo": s.get("tipo"),
                                "lpu": s.get("lpu"),
                                "total_executado": round(float(s.get("total_executado") or 0.0), 4),
                                "valor_total": round(float(s.get("valor_total") or 0.0), 2),
                            }
                            for s in fin_res["resumo_por_servico"]
                        ],
                    },
                    "lpu_totals": lpu_totals,
                }

            # 4. Smoke real dentro de softforge-dev-api (escolhe obra rica com recusados + dia com fotos e valores)
            smoke_obra = None
            for ob in obras:
                rec_cnt = int(
                    (
                        await session.execute(
                            select(func.count(RdoProjetoElementoHistorico.id)).where(
                                RdoProjetoElementoHistorico.obra_id == ob.id,
                                RdoProjetoElementoHistorico.acao == "reprovado",
                            )
                        )
                    ).scalar_one()
                    or 0
                )
                if rec_cnt > 0:
                    smoke_obra = ob
                    break
            if smoke_obra is None and obras:
                smoke_obra = obras[0]

            # Escolhe um dia real com evidências ativas E rdo_diario com valores
            smoke_day_row = (
                await session.execute(
                    select(RdoDiario.data, func.count(RdoEvidencia.id).label("ev_cnt"))
                    .join(
                        RdoEvidencia,
                        (RdoEvidencia.obra_id == RdoDiario.obra_id)
                        & (RdoEvidencia.data_msg == RdoDiario.data)
                        & (RdoEvidencia.excluida.is_(False))
                        & (RdoEvidencia.incluir_relatorio.is_(True))
                        & (RdoEvidencia.stored_file_id.is_not(None)),
                    )
                    .where(
                        RdoDiario.obra_id == smoke_obra.id,
                        RdoDiario.data.is_not(None),
                        RdoDiario.sem_producao.is_(False),
                    )
                    .group_by(RdoDiario.data)
                    .order_by(func.count(RdoEvidencia.id).desc(), RdoDiario.data.desc())
                    .limit(1)
                )
            ).first()
            smoke_data_iso = str(smoke_day_row[0])[:10] if smoke_day_row else None
            if not smoke_data_iso:
                fallback_day = (
                    await session.execute(
                        select(RdoDiario.data)
                        .where(RdoDiario.obra_id == smoke_obra.id, RdoDiario.data.is_not(None))
                        .order_by(RdoDiario.data.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                smoke_data_iso = str(fallback_day)[:10] if fallback_day else "2026-01-01"

            # 4.1 Excel .xlsx via exportar_diario_excel
            xlsx_bytes, xlsx_filename = await exportar_diario_excel(
                session, ws.id, smoke_obra.id, smoke_data_iso
            )
            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
            filled_cells = 0
            value_errors = 0
            images_count = 0
            for sname in wb.sheetnames:
                ws_sheet = wb[sname]
                images_count += len(getattr(ws_sheet, "_images", []))
                for row in ws_sheet.iter_rows(values_only=True):
                    for cell_val in row:
                        if cell_val is not None and str(cell_val).strip() != "":
                            filled_cells += 1
                            if "#VALUE!" in str(cell_val):
                                value_errors += 1
            excel_smoke = {
                "ok": len(xlsx_bytes) > 5000 and len(wb.sheetnames) > 0 and filled_cells > 0 and value_errors == 0,
                "filename": xlsx_filename,
                "size_bytes": len(xlsx_bytes),
                "sheetnames": list(wb.sheetnames),
                "filled_cells_count": filled_cells,
                "images_count": images_count,
                "value_errors_count": value_errors,
            }

            # 4.2 Os 4 PDFs em ReportLab
            pdf_specs = [
                (
                    "relatorio_fotografico",
                    await gerar_pdf_relatorio_fotografico(
                        session,
                        ws.id,
                        smoke_obra.id,
                        data_inicio=smoke_data_iso,
                        data_fim=smoke_data_iso,
                    ),
                ),
                (
                    "mesa_servicos",
                    await gerar_pdf_mesa_servicos(session, ws.id, smoke_obra.id),
                ),
                (
                    "mesa_recusados",
                    await gerar_pdf_mesa_recusados(
                        session, ws.id, smoke_obra.id, incluir_fotos=True
                    ),
                ),
                (
                    "relatorio_financeiro",
                    await gerar_pdf_relatorio_financeiro(session, ws.id, smoke_obra.id),
                ),
            ]
            pdfs_smoke = {}
            all_pdfs_ok = True
            for key, (pdf_bytes, pdf_name) in pdf_specs:
                has_hdr = bool(pdf_bytes.startswith(b"%PDF-"))
                sz = len(pdf_bytes)
                ok = has_hdr and sz > 1000
                if not ok:
                    all_pdfs_ok = False
                pdfs_smoke[key] = {
                    "ok": ok,
                    "filename": pdf_name,
                    "size_bytes": sz,
                    "has_pdf_header": has_hdr,
                }
            pdfs_smoke["all_4_ok"] = all_pdfs_ok

            # 4.3 Leitura real de imagem via fotos_service.obter_midia_evidencia com thumb=True (Pillow)
            staff_prof_row = (
                await session.execute(
                    select(RdoUserProfile, User)
                    .join(User, User.id == RdoUserProfile.user_id)
                    .where(
                        RdoUserProfile.workspace_id == ws.id,
                        RdoUserProfile.perfil == "admin",
                    )
                    .limit(1)
                )
            ).first()
            if staff_prof_row is None:
                staff_prof_row = (
                    await session.execute(
                        select(RdoUserProfile, User)
                        .join(User, User.id == RdoUserProfile.user_id)
                        .where(
                            RdoUserProfile.workspace_id == ws.id,
                            RdoUserProfile.perfil != "prestador",
                        )
                        .limit(1)
                    )
                ).first()
            if staff_prof_row is None or first_readable_ev_id is None:
                thumb_smoke = {
                    "ok": False,
                    "error": "Sem perfil staff ou evidência legível para smoke de miniatura.",
                }
            else:
                st_prof, st_user = staff_prof_row
                st_member = (
                    await session.execute(
                        select(WorkspaceMember).where(
                            WorkspaceMember.workspace_id == ws.id,
                            WorkspaceMember.user_id == st_user.id,
                        )
                    )
                ).scalar_one_or_none()
                actor_ctx = RdoActorContext(
                    workspace=ws,
                    user=st_user,
                    member=st_member,
                    person=None,
                    profile=st_prof,
                    perfil=st_prof.perfil,
                )
                midia_res = await obter_midia_evidencia(
                    session, actor_ctx, first_readable_ev_id, thumb=True
                )
                raw_thumb = midia_res.get("content") or b""
                with PILImage.open(io.BytesIO(raw_thumb)) as pil_im:
                    pil_im.load()
                    img_fmt = str(pil_im.format or "")
                    img_w, img_h = pil_im.size
                thumb_smoke = {
                    "ok": (not midia_res.get("not_modified")) and len(raw_thumb) > 0 and img_w > 0 and img_h > 0,
                    "evidencia_id": str(first_readable_ev_id),
                    "media_type": str(midia_res.get("media_type") or ""),
                    "size_bytes": len(raw_thumb),
                    "image_format": img_fmt,
                    "width": img_w,
                    "height": img_h,
                }

            return {
                "workspace_id": str(ws.id),
                "workspace_slug": ws.slug,
                "postgres_counts": pg_counts,
                "staff_profiles_count": staff_profiles,
                "prestador_profiles_count": prestador_profiles,
                "total_profiles_count": total_profiles,
                "prestadores_group_links_count": prestadores_group_links,
                "prestadores_in_workspace_members": prestadores_in_wm,
                "media_integrity": media_integrity,
                "obras": sf_obras,
                "smoke_tests": {
                    "obra_legacy_id": int(smoke_obra.legacy_id or 0) if smoke_obra else None,
                    "obra_id": str(smoke_obra.id) if smoke_obra else None,
                    "obra_nome": smoke_obra.nome if smoke_obra else None,
                    "data_iso": smoke_data_iso,
                    "excel_export": excel_smoke,
                    "pdfs_reportlab": pdfs_smoke,
                    "media_thumb_pillow": thumb_smoke,
                },
            }
        finally:
            await session.rollback()


def _main():
    payload = json.loads(gzip.decompress(base64.b64decode(sys.stdin.read().strip())).decode("utf-8"))
    result = asyncio.run(main_async(payload))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    _main()
'''


def run_container_audit(container: str, workspace_slug: str) -> dict[str, Any]:
    payload = {
        "workspace_slug": workspace_slug,
        "table_pairs": [list(pair) for pair in TABLE_PAIRS],
    }
    b64_payload = base64.b64encode(
        gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    ).decode("ascii")

    proc = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", CONTAINER_AUDIT_CODE],
        input=b64_payload,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"Falha ao executar auditoria dentro de '{container}':\n{err}")

    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"Nenhuma saída JSON recebida de '{container}'.")
    return json.loads(lines[-1])


def compare_audit(sqlite_data: dict[str, Any], sf_data: dict[str, Any]) -> dict[str, Any]:
    mismatches: list[str] = []

    sq_counts = sqlite_data["sqlite_counts"]
    pg_counts = sf_data["postgres_counts"]

    # 1. Contagens exatas das 30 tabelas
    table_mismatches: list[str] = []
    for src_tbl, tgt_tbl in TABLE_PAIRS:
        sc = int(sq_counts[src_tbl])
        tc = int(pg_counts[tgt_tbl])
        if sc != tc:
            table_mismatches.append(f"table_count:{src_tbl}->{tgt_tbl}: sqlite={sc}, postgres={tc}")

    expected_staff = int(sq_counts["usuarios"])
    expected_prestadores = int(sq_counts["pessoas"])
    expected_profiles = expected_staff + expected_prestadores

    if sf_data["staff_profiles_count"] != expected_staff:
        table_mismatches.append(
            f"staff_profiles: sqlite={expected_staff}, postgres={sf_data['staff_profiles_count']}"
        )
    if sf_data["prestador_profiles_count"] != expected_prestadores:
        table_mismatches.append(
            f"prestador_profiles: sqlite={expected_prestadores}, postgres={sf_data['prestador_profiles_count']}"
        )
    if sf_data["total_profiles_count"] != expected_profiles:
        table_mismatches.append(
            f"total_profiles: sqlite={expected_profiles}, postgres={sf_data['total_profiles_count']}"
        )
    if sf_data["prestadores_group_links_count"] != expected_prestadores:
        table_mismatches.append(
            f"prestadores_group_links: expected={expected_prestadores}, actual={sf_data['prestadores_group_links_count']}"
        )
    if sf_data["prestadores_in_workspace_members"] != 0:
        table_mismatches.append(
            f"zero_member_violation: prestadores_in_workspace_members={sf_data['prestadores_in_workspace_members']}"
        )
    mismatches.extend(table_mismatches)

    # 2. Integridade de mídias
    media = sf_data["media_integrity"]
    media["total_evidencias_sqlite"] = int(sq_counts["whatsapp_evidencias"])
    if media["container_uid"] != 10001:
        mismatches.append(f"media_container_uid: expected=10001, actual={media['container_uid']}")
    if media["sample_size"] == 0:
        mismatches.append("media_sample_empty: nenhuma evidência amostrada")
    if media["sample_permission_errors"] > 0:
        mismatches.append(f"media_permission_errors: {media['sample_permission_errors']}")
    if media["sample_missing_files"] > 0:
        mismatches.append(f"media_missing_files: {media['sample_missing_files']}")
    if media["sample_size_mismatches"] > 0:
        mismatches.append(f"media_size_mismatches: {media['sample_size_mismatches']}")
    if media["evidencias_with_stored_file_id"] == 0:
        mismatches.append("media_no_stored_file_id_linked")

    # 3. Métricas operacionais por obra
    obras_report: list[dict[str, Any]] = []
    sq_obras = sqlite_data["obras"]
    sf_obras = {int(k): v for k, v in sf_data["obras"].items()}

    for leg_oid in sorted(sq_obras.keys()):
        sq_ob = sq_obras[leg_oid]
        sf_ob = sf_obras.get(leg_oid)
        if sf_ob is None:
            mismatches.append(f"obra_missing_in_postgres: legacy_id={leg_oid}")
            continue

        # 3.1 MESA
        mesa_match = sq_ob["mesa"] == sf_ob["mesa"]
        if not mesa_match:
            mismatches.append(
                f"obra_{leg_oid}_mesa: sqlite={sq_ob['mesa']} postgres={sf_ob['mesa']}"
            )

        # 3.2 Pendências histórico
        pend_match = sq_ob["pendencias_historico"] == sf_ob["pendencias_historico"]
        if not pend_match:
            mismatches.append(
                f"obra_{leg_oid}_pendencias: sqlite={sq_ob['pendencias_historico']} postgres={sf_ob['pendencias_historico']}"
            )

        # 3.3 Fusões únicas (1.1)
        fus_match = sq_ob["fusoes_unicas_1_1"] == sf_ob["fusoes_unicas_1_1"]
        if not fus_match:
            mismatches.append(
                f"obra_{leg_oid}_fusoes_unicas: sqlite={sq_ob['fusoes_unicas_1_1']} postgres={sf_ob['fusoes_unicas_1_1']}"
            )

        # 3.4 Saldos CGM (com comparação por SAP e tolerância 1e-3 para ponto flutuante)
        sq_saps = sq_ob["cgm_painel"]["saldos_por_sap"]
        sf_saps = sf_ob["cgm_painel"]["saldos_por_sap"]
        sap_diffs = []
        for sap in sorted(set(sq_saps.keys()) | set(sf_saps.keys())):
            v_sq = float(sq_saps.get(sap, 0.0))
            v_sf = float(sf_saps.get(sap, 0.0))
            if abs(v_sq - v_sf) > 0.001:
                sap_diffs.append({"sap": sap, "sqlite": v_sq, "softforge": v_sf})

        cgm_match = (
            sq_ob["cgm_painel"]["total_itens"] == sf_ob["cgm_painel"]["total_itens"]
            and sq_ob["cgm_painel"]["deficitarios"] == sf_ob["cgm_painel"]["deficitarios"]
            and abs(sq_ob["cgm_painel"]["soma_orcado"] - sf_ob["cgm_painel"]["soma_orcado"]) <= 0.01
            and abs(sq_ob["cgm_painel"]["soma_e_total"] - sf_ob["cgm_painel"]["soma_e_total"]) <= 0.01
            and abs(sq_ob["cgm_painel"]["soma_aplicado"] - sf_ob["cgm_painel"]["soma_aplicado"]) <= 0.01
            and abs(sq_ob["cgm_painel"]["soma_saldo_atual"] - sf_ob["cgm_painel"]["soma_saldo_atual"]) <= 0.01
            and len(sap_diffs) == 0
        )
        if not cgm_match:
            mismatches.append(
                f"obra_{leg_oid}_cgm: sap_diffs={len(sap_diffs)}, "
                f"sqlite_saldo={sq_ob['cgm_painel']['soma_saldo_atual']}, "
                f"sf_saldo={sf_ob['cgm_painel']['soma_saldo_atual']}"
            )

        # 3.5 Financeiro + totais LPU (1.1, 1.2, 1.4, 3.1)
        lpu_match = sq_ob["lpu_totals"] == sf_ob["lpu_totals"]
        if not lpu_match:
            mismatches.append(
                f"obra_{leg_oid}_lpu_totals: sqlite={sq_ob['lpu_totals']} postgres={sf_ob['lpu_totals']}"
            )

        sq_cgm_summary = {k: v for k, v in sq_ob["cgm_painel"].items() if k != "saldos_por_sap"}
        sf_cgm_summary = {k: v for k, v in sf_ob["cgm_painel"].items() if k != "saldos_por_sap"}

        obras_report.append(
            {
                "legacy_obra_id": leg_oid,
                "obra_id": sf_ob["obra_id"],
                "obra_nome": sf_ob["obra_nome"],
                "mesa": {
                    "match": mesa_match,
                    "sqlite": sq_ob["mesa"],
                    "softforge": sf_ob["mesa"],
                },
                "pendencias_historico": {
                    "match": pend_match,
                    "sqlite": sq_ob["pendencias_historico"],
                    "softforge": sf_ob["pendencias_historico"],
                },
                "fusoes_unicas_1_1": {
                    "match": fus_match,
                    "sqlite": sq_ob["fusoes_unicas_1_1"],
                    "softforge": sf_ob["fusoes_unicas_1_1"],
                },
                "cgm_painel": {
                    "match": cgm_match,
                    "sap_diffs_count": len(sap_diffs),
                    "sqlite": sq_cgm_summary,
                    "softforge": sf_cgm_summary,
                },
                "relatorio_financeiro_mesa": {
                    "lpu_totals_match": lpu_match,
                    "sqlite_lpu_totals": sq_ob["lpu_totals"],
                    "softforge_lpu_totals": sf_ob["lpu_totals"],
                    "softforge_resumo": sf_ob["relatorio_financeiro_mesa"],
                },
            }
        )

    # 4. Smoke tests
    smoke = sf_data["smoke_tests"]
    if not smoke["excel_export"]["ok"]:
        mismatches.append(f"smoke_excel_failed: {smoke['excel_export']}")
    if not smoke["pdfs_reportlab"]["all_4_ok"]:
        mismatches.append(f"smoke_pdfs_failed: {smoke['pdfs_reportlab']}")
    if not smoke["media_thumb_pillow"]["ok"]:
        mismatches.append(f"smoke_thumb_pillow_failed: {smoke['media_thumb_pillow']}")

    return {
        "status": "PASS" if not mismatches else "FAIL",
        "audited_at": datetime.now(UTC).isoformat(),
        "sqlite_path": DEFAULT_SQLITE_PATH,
        "workspace_slug": sf_data["workspace_slug"],
        "workspace_id": sf_data["workspace_id"],
        "table_parity": {
            "tables_checked": 30,
            "obras_count": pg_counts["rdo_obras"],
            "staff_profiles_count": sf_data["staff_profiles_count"],
            "prestador_profiles_count": sf_data["prestador_profiles_count"],
            "total_profiles_count": sf_data["total_profiles_count"],
            "prestadores_group_links_count": sf_data["prestadores_group_links_count"],
            "prestadores_in_workspace_members": sf_data["prestadores_in_workspace_members"],
            "sqlite_counts": sq_counts,
            "postgres_counts": pg_counts,
            "mismatches": table_mismatches,
        },
        "media_integrity": media,
        "operational_metrics_by_obra": obras_report,
        "smoke_tests": smoke,
        "mismatches": mismatches,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Auditoria 1:1 de paridade RDO (SQLite produção mode=ro) vs SoftForge (dev)."
    )
    parser.add_argument(
        "--sqlite-path",
        default=DEFAULT_SQLITE_PATH,
        help=f"Caminho read-only para o banco SQLite legado (padrão: {DEFAULT_SQLITE_PATH}).",
    )
    parser.add_argument(
        "--workspace-slug",
        default=DEFAULT_WORKSPACE_SLUG,
        help=f"Slug do workspace alvo no SoftForge (padrão: {DEFAULT_WORKSPACE_SLUG}).",
    )
    parser.add_argument(
        "--container",
        default=DEFAULT_CONTAINER,
        help=f"Container da API SoftForge para auditoria e smoke tests (padrão: {DEFAULT_CONTAINER}).",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_REPORT_PATH,
        help=f"Caminho para salvar o relatório JSON (padrão: {DEFAULT_REPORT_PATH}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sqlite_data = collect_sqlite_baseline(Path(args.sqlite_path))
    sf_data = run_container_audit(args.container, args.workspace_slug)
    report = compare_audit(sqlite_data, sf_data)
    report["sqlite_path"] = str(args.sqlite_path)

    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    out_path = Path(args.output)
    out_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
