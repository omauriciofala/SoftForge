"""Deep Module da Entrevista no pipeline DevTasks: compilador curado, gerador de plano e autoavaliação."""

from __future__ import annotations

import json
import math
import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.config import settings
from src.core.errors import AppException
from src.core.logging import logger
from src.slices.dev_tasks.models import (
    DevTask,
    DevTaskNote,
    DevTaskNoteType,
    DevTaskStatus,
    normalize_dev_task_status,
)
from src.slices.dev_tasks.schemas import (
    DevTaskAnswerQuestionRequest,
    DevTaskAnswerQuestionResponse,
    DevTaskCompileInterviewRequest,
    DevTaskCompileInterviewResponse,
    DevTaskCurationMetrics,
    DevTaskDraftPlanRequest,
    DevTaskDraftPlanResponse,
    DevTaskReopenInterview,
    DevTaskResponse,
    DevTaskSelfEvaluateRequest,
    DevTaskSelfEvaluationCheck,
    DevTaskSelfEvaluationResponse,
)

INTERVIEW_SECTION_TITLES: tuple[str, ...] = (
    "Objetivo",
    "Contexto",
    "Escopo (Inclui)",
    "Fora de Escopo (Não inclui)",
    "Decisões",
    "Premissas",
    "Perguntas em Aberto",
    "Riscos",
    "Arquivos e Áreas Afetadas",
    "Critérios de Aceite",
    "Verificação",
    "Parking Lot",
)

_PLACEHOLDER_PATTERNS: frozenset[str] = frozenset(
    {
        "",
        "-",
        "a definir",
        "(a definir)",
        "nenhum",
        "nenhuma",
        "nenhuma pendencia",
        "nenhuma pendencia bloqueante registrada",
        "sem pendencias",
        "n/a",
        "na",
        "tbd",
        "todo",
        "???",
    }
)

_OPEN_QUESTION_CLOSURE_PREFIXES: tuple[str, ...] = (
    "nenhuma pendencia",
    "nenhuma pendente",
    "nenhum pendente",
    "nenhuma pergunta",
    "nenhum ponto em aberto",
    "nenhuma duvida",
    "nenhuma questao",
    "nenhuma ambiguidade",
    "sem perguntas",
    "sem pendencias",
    "sem duvidas",
    "sem pontos em aberto",
    "atende",
    "nada em aberto",
    "nada pendente",
    "tudo respondido",
    "tudo esclarecido",
    "tudo definido",
    "tudo alinhado",
    "tudo resolvido",
    "entrevista encerrada",
    "nao ha perguntas",
    "nao ha pendencias",
    "nao existem perguntas",
    "zero pendencias",
    "zero perguntas",
    "no open questions",
    "none",
)

_ANSWERED_QUESTION_RE = re.compile(
    r"(?:\*\*\s*resposta\s*:\s*\*\*|\bresposta\s*:|\brespondid[oa]\s*:)",
    flags=re.IGNORECASE,
)

_ANSWERABLE_STATUSES: frozenset[str] = frozenset(
    {
        DevTaskStatus.INTERVIEW.value,
        DevTaskStatus.PLANNED.value,
        DevTaskStatus.BLOCKED.value,
        DevTaskStatus.REVIEW.value,
    }
)

_FILE_TOKEN_RE = re.compile(
    r"`([A-Za-z0-9_./*-]+\.[A-Za-z0-9]{1,10}|[A-Za-z0-9_.-]+/[A-Za-z0-9_./*-]+)`"
)
_BARE_PATH_RE = re.compile(
    r"\b((?:apps|services|tools|docs|src|tests)/[A-Za-z0-9_./*-]+|[A-Za-z0-9_.-]+\.(?:py|ts|tsx|js|jsx|sql|md|rs|sh|yml|yaml))\b"
)
_CMD_LINE_RE = re.compile(
    r"^(?:\$\s*)?(pytest|python3?|npm|npx|pnpm|yarn|ruff|mypy|docker|\./tools/|\./scripts/|uv|cargo)\b"
)


def _strip_accents_lower(raw: str) -> str:
    norm = unicodedata.normalize("NFKD", raw or "")
    ascii_txt = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9\s/()]+", " ", ascii_txt.lower()).strip()


def estimate_tokens(raw: str | None) -> int:
    """Estima tokens compatível com promptEditorUtils.ts (~PT-BR/código)."""
    normalized = (raw or "").strip()
    if not normalized:
        return 0
    words = len(normalized.split())
    char_est = math.ceil(len(normalized) / 3.6)
    word_est = math.ceil(words * 1.35)
    return max(1, round((char_est + word_est) / 2))


def compact_markdown(raw: str | None) -> str:
    """Remove espaços à direita e excesso de quebras preservando formatação Markdown."""
    if not raw:
        return ""
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _curation_metrics(raw_text: str, compiled_text: str) -> DevTaskCurationMetrics:
    raw_tokens = estimate_tokens(raw_text)
    compiled_tokens = estimate_tokens(compiled_text)
    tokens_saved = max(0, raw_tokens - compiled_tokens)
    reduction_pct = round((tokens_saved / raw_tokens) * 100.0, 1) if raw_tokens > 0 else 0.0
    return DevTaskCurationMetrics(
        raw_tokens=raw_tokens,
        compiled_tokens=compiled_tokens,
        tokens_saved=tokens_saved,
        reduction_pct=reduction_pct,
    )


def _canonical_section_for_heading(heading_text: str) -> str | None:
    norm = _strip_accents_lower(heading_text)
    norm = re.sub(r"^\d+[.)\s-]+", "", norm).strip()
    if not norm:
        return None

    alias_rules: tuple[tuple[tuple[str, ...], str], ...] = (
        (("fora de escopo", "nao inclui", "nao objetivos", "out of scope"), "Fora de Escopo (Não inclui)"),
        (("escopo", "inclui", "scope"), "Escopo (Inclui)"),
        (("objetivo", "goal"), "Objetivo"),
        (("contexto", "context"), "Contexto"),
        (("decis",), "Decisões"),
        (("premiss", "assump"), "Premissas"),
        (("pergunt", "em aberto", "open question"), "Perguntas em Aberto"),
        (("risco", "risk"), "Riscos"),
        (("arquivo", "area", "target", "impactad"), "Arquivos e Áreas Afetadas"),
        (("criterio", "aceite", "acceptance"), "Critérios de Aceite"),
        (("verific", "guardrail", "teste", "validation"), "Verificação"),
        (("parking", "futuro", "backlog"), "Parking Lot"),
    )
    for keywords, canonical in alias_rules:
        if any(kw in norm for kw in keywords):
            return canonical
    return None


def parse_compilation_sections(markdown: str | None) -> dict[str, str]:
    """Extrai seções canônicas da Compilação estruturada em Markdown."""
    sections: dict[str, list[str]] = {title: [] for title in INTERVIEW_SECTION_TITLES}
    current: str | None = None
    unscoped_lines: list[str] = []

    for line in (markdown or "").replace("\r\n", "\n").split("\n"):
        stripped_line = line.strip()
        if stripped_line.startswith("#"):
            hash_count = len(stripped_line) - len(stripped_line.lstrip("#"))
            rest_heading = stripped_line[hash_count:]
            if 1 <= hash_count <= 3 and rest_heading[:1].isspace() and rest_heading.strip():
                matched_title = _canonical_section_for_heading(rest_heading.strip())
                if matched_title is not None:
                    current = matched_title
                    continue
        if current is not None:
            sections[current].append(line)
        else:
            unscoped_lines.append(line)

    out = {k: "\n".join(v).strip() for k, v in sections.items()}
    loose = "\n".join(unscoped_lines).strip()
    if loose and not out["Contexto"]:
        out["Contexto"] = loose
    return out


def render_compilation_sections(sections: dict[str, str]) -> str:
    """Renderiza as 12 seções canônicas da Compilação de forma compacta."""
    parts: list[str] = []
    for title in INTERVIEW_SECTION_TITLES:
        body = (sections.get(title) or "").strip()
        if not body:
            body = (
                "- Nenhuma pendência bloqueante registrada."
                if title == "Perguntas em Aberto"
                else "- A definir."
            )
        parts.append(f"## {title}\n{body}")
    return compact_markdown("\n\n".join(parts))


def _strip_bullet_prefix(line: str) -> str:
    cleaned = line.strip()
    cleaned = re.sub(r"^(?:[-*•]+|\d+[.)]|\[[ xX]\])\s*", "", cleaned).strip()
    return cleaned


def _is_placeholder_text(raw: str | None) -> bool:
    clean = _strip_accents_lower(_strip_bullet_prefix(raw or ""))
    return clean in _PLACEHOLDER_PATTERNS


def _is_placeholder_question(value: str | None) -> bool:
    """Reconhece encerramentos e ausência de perguntas em aberto de forma tolerante por prefixo."""
    stripped = _strip_bullet_prefix(value or "")
    if _is_placeholder_text(stripped):
        return True
    clean = _strip_accents_lower(stripped)
    if not clean:
        return True
    return any(clean.startswith(prefix) for prefix in _OPEN_QUESTION_CLOSURE_PREFIXES)


def _is_answered_question(value: str | None) -> bool:
    """Detecta marcadores explícitos de resposta inline (**Resposta:**, Resposta:, Respondido:)."""
    raw = (value or "").strip()
    if not raw:
        return False
    return bool(_ANSWERED_QUESTION_RE.search(raw))


def _extract_meaningful_bullets(
    body: str | None,
    *,
    open_questions_mode: bool = False,
) -> list[str]:
    if not body:
        return []
    items: list[str] = []
    seen: set[str] = set()
    for raw_line in body.splitlines():
        item = _strip_bullet_prefix(raw_line)
        if not item or _is_placeholder_text(item):
            continue
        if open_questions_mode and (
            _is_placeholder_question(item) or _is_answered_question(item)
        ):
            continue
        key = item.lower()
        if key not in seen:
            seen.add(key)
            items.append(item)
    return items


def _has_meaningful_content(body: str | None) -> bool:
    return bool(_extract_meaningful_bullets(body))


def _contains_unresolved_markers(raw: str | None) -> bool:
    if not raw:
        return False
    return bool(re.search(r"\b(?:TODO|TBD)\b|\?\?\?", raw, flags=re.IGNORECASE))


def _extract_target_files_from_section(body: str | None) -> list[str]:
    if not body:
        return []
    files: list[str] = []
    seen: set[str] = set()
    for raw_line in body.splitlines():
        item = _strip_bullet_prefix(raw_line)
        if not item or _is_placeholder_text(item):
            continue
        backtick_matches = _FILE_TOKEN_RE.findall(item)
        if backtick_matches:
            for candidate in backtick_matches:
                norm = candidate.strip()
                if norm and norm not in seen:
                    seen.add(norm)
                    files.append(norm)
            continue
        bare_matches = _BARE_PATH_RE.findall(item)
        if bare_matches:
            for candidate in bare_matches:
                norm = candidate.strip()
                if norm and norm not in seen:
                    seen.add(norm)
                    files.append(norm)
            continue
        if len(item) <= 140 and item not in seen:
            seen.add(item)
            files.append(item)
    return files


def _extract_verification_command_from_section(body: str | None, fallback_cmd: str | None) -> str:
    clean_fallback = (fallback_cmd or "").strip() or "python3 tools/scripts/verify.py"
    if not body:
        return clean_fallback

    fenced = re.findall(r"```(?:bash|sh|zsh|text)?\s*\n(.*?)```", body, flags=re.DOTALL)
    for block in fenced:
        for line in str(block).splitlines():
            cmd = line.strip().removeprefix("$").strip()
            if cmd and not _is_placeholder_text(cmd):
                return str(cmd)[:500]

    inline_ticks = re.findall(r"`([^`]{3,300})`", body)
    for candidate in inline_ticks:
        cmd = str(candidate).strip().removeprefix("$").strip()
        if _CMD_LINE_RE.match(cmd) or (" " in cmd and "/" in cmd):
            return str(cmd)[:500]

    for raw_line in body.splitlines():
        line = _strip_bullet_prefix(raw_line)
        if not line or _is_placeholder_text(line):
            continue
        if _CMD_LINE_RE.match(line):
            return line.removeprefix("$").strip()[:500]

    return clean_fallback[:500]


def evaluate_dev_task_readiness(
    *,
    title: str,
    instruction: str | None = None,
    interview_summary: str | None = None,
    plan_markdown: str | None = None,
    target_files: Sequence[str] | None = None,
    acceptance_criteria: Sequence[str] | None = None,
    verification_command: str | None = None,
    execution_prompt: str | None = None,
) -> DevTaskSelfEvaluationResponse:
    """Autoavaliação determinística de completude, clareza e curadoria de tokens."""
    summary_text = (interview_summary or "").strip()
    instr_text = (instruction or "").strip()
    plan_text = (plan_markdown or "").strip()
    exec_text = (execution_prompt or "").strip()
    verify_cmd = (verification_command or "").strip()
    clean_files = [str(f).strip() for f in (target_files or []) if str(f).strip()]
    clean_criteria = [str(c).strip() for c in (acceptance_criteria or []) if str(c).strip()]

    sections = parse_compilation_sections(summary_text)
    open_questions = _extract_meaningful_bullets(
        sections.get("Perguntas em Aberto"),
        open_questions_mode=True,
    )

    checks: list[DevTaskSelfEvaluationCheck] = []
    warnings: list[str] = []
    score = 0

    # 1. Objetivo e Contexto (15 pts)
    has_obj = _has_meaningful_content(sections.get("Objetivo"))
    has_ctx = _has_meaningful_content(sections.get("Contexto"))
    if (has_obj and has_ctx) or (len(summary_text) >= 80 and len(instr_text) >= 15):
        score += 15
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="objective_context",
                label="Objetivo e Contexto",
                status="pass",
                detail="Objetivo e contexto arquitetural claramente definidos.",
            )
        )
    elif has_obj or has_ctx or len(instr_text) >= 15 or len(summary_text) >= 20:
        score += 8
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="objective_context",
                label="Objetivo e Contexto",
                status="warn",
                detail="Contexto parcial — detalhe melhor Objetivo e Contexto na Compilação.",
            )
        )
        warnings.append("Objetivo ou Contexto ainda estão genéricos.")
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="objective_context",
                label="Objetivo e Contexto",
                status="fail",
                detail="Compilação e instrução sem objetivo claro.",
            )
        )

    # 2. Fronteiras de Escopo (10 pts)
    has_in = _has_meaningful_content(sections.get("Escopo (Inclui)"))
    has_out = _has_meaningful_content(sections.get("Fora de Escopo (Não inclui)"))
    if has_in and has_out:
        score += 10
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="scope_boundaries",
                label="Escopo (Inclui / Não inclui)",
                status="pass",
                detail="Limites do que entra e do que fica fora do escopo definidos.",
            )
        )
    elif has_in or has_out:
        score += 5
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="scope_boundaries",
                label="Escopo (Inclui / Não inclui)",
                status="warn",
                detail="Defina explicitamente também o que NÃO entra no escopo para evitar drift.",
            )
        )
        warnings.append("Delimitação incompleta entre Escopo Inclui e Fora de Escopo.")
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="scope_boundaries",
                label="Escopo (Inclui / Não inclui)",
                status="fail",
                detail="Escopo (Inclui e Não inclui) ausente na compilação.",
            )
        )

    # 3. Decisões, Premissas e Riscos (10 pts)
    meta_filled = sum(
        1
        for key in ("Decisões", "Premissas", "Riscos")
        if _has_meaningful_content(sections.get(key))
    )
    if meta_filled >= 2:
        score += 10
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="decisions_risks",
                label="Decisões, Premissas e Riscos",
                status="pass",
                detail=f"{meta_filled}/3 seções de governança técnica preenchidas.",
            )
        )
    elif meta_filled == 1:
        score += 5
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="decisions_risks",
                label="Decisões, Premissas e Riscos",
                status="warn",
                detail="Registre decisões, premissas ou riscos principais antes de fechar o plano.",
            )
        )
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="decisions_risks",
                label="Decisões, Premissas e Riscos",
                status="fail",
                detail="Nenhuma decisão, premissa ou risco documentado.",
            )
        )

    # 4. Perguntas em Aberto (10 pts)
    if not summary_text:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="open_questions",
                label="Perguntas em Aberto",
                status="fail",
                detail="Compilação estruturada da entrevista ainda não gerada.",
            )
        )
        warnings.append("Gere ou preencha a Compilação estruturada da entrevista.")
    elif open_questions:
        score += 4
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="open_questions",
                label="Perguntas em Aberto",
                status="warn",
                detail=f"{len(open_questions)} pergunta(s) em aberto aguardando resposta do operador.",
            )
        )
        for q in open_questions[:5]:
            warnings.append(f"Pergunta em aberto: {q}")
    else:
        score += 10
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="open_questions",
                label="Perguntas em Aberto",
                status="pass",
                detail="Sem perguntas pendentes ou ambiguidades bloqueantes.",
            )
        )

    # 5. Arquivos-Alvo (15 pts)
    inferred_files = clean_files or _extract_target_files_from_section(
        sections.get("Arquivos e Áreas Afetadas")
    )
    if clean_files and not any(_is_placeholder_text(f) for f in clean_files):
        score += 15
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="target_files",
                label="Arquivos-Alvo",
                status="pass",
                detail=f"{len(clean_files)} caminho(s) concreto(s) mapeado(s).",
            )
        )
    elif inferred_files:
        score += 8
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="target_files",
                label="Arquivos-Alvo",
                status="warn",
                detail=f"{len(inferred_files)} caminho(s) na compilação; revise no contrato de plano.",
            )
        )
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="target_files",
                label="Arquivos-Alvo",
                status="fail",
                detail="Nenhum arquivo-alvo informado.",
            )
        )

    # 6. Critérios de Aceite (15 pts)
    inferred_criteria = clean_criteria or _extract_meaningful_bullets(
        sections.get("Critérios de Aceite")
    )
    if clean_criteria and not any(_is_placeholder_text(c) for c in clean_criteria):
        score += 15
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="acceptance_criteria",
                label="Critérios de Aceite",
                status="pass",
                detail=f"{len(clean_criteria)} critério(s) verificável(is) definido(s).",
            )
        )
    elif inferred_criteria:
        score += 8
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="acceptance_criteria",
                label="Critérios de Aceite",
                status="warn",
                detail="Critérios presentes na compilação; consolide na lista final do plano.",
            )
        )
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="acceptance_criteria",
                label="Critérios de Aceite",
                status="fail",
                detail="Nenhum critério de aceite definido.",
            )
        )

    # 7. Comando de Verificação (15 pts)
    if verify_cmd and not _contains_unresolved_markers(verify_cmd):
        score += 15
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="verification_command",
                label="Comando de Verificação",
                status="pass",
                detail=f"Guardrail configurado: {verify_cmd[:100]}",
            )
        )
    elif verify_cmd:
        score += 7
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="verification_command",
                label="Comando de Verificação",
                status="warn",
                detail="Comando contém marcadores pendentes (TODO/TBD).",
            )
        )
        warnings.append("Substitua placeholders no comando de verificação.")
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="verification_command",
                label="Comando de Verificação",
                status="fail",
                detail="Comando determinístico de verificação ausente.",
            )
        )

    # 8. Curadoria do Prompt de Execução (10 pts)
    effective_prompt = exec_text or plan_text
    prompt_tokens = estimate_tokens(effective_prompt)
    if exec_text and prompt_tokens <= 2500 and not _contains_unresolved_markers(exec_text):
        score += 10
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="prompt_curation",
                label="Prompt de Execução Curado",
                status="pass",
                detail=f"Prompt de execução enxuto e curado (~{prompt_tokens} tokens).",
            )
        )
    elif effective_prompt:
        score += 5
        detail_msg = (
            f"Prompt longo (~{prompt_tokens} tokens > 2500) — enxugue antes de executar."
            if prompt_tokens > 2500
            else "Plano presente; gere ou revise um execution_prompt curado."
        )
        if _contains_unresolved_markers(effective_prompt):
            detail_msg = "Prompt contém marcadores TODO/TBD pendentes."
            warnings.append("Prompt ou plano ainda contém marcadores TODO/TBD.")
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="prompt_curation",
                label="Prompt de Execução Curado",
                status="warn",
                detail=detail_msg,
            )
        )
    else:
        checks.append(
            DevTaskSelfEvaluationCheck(
                id="prompt_curation",
                label="Prompt de Execução Curado",
                status="fail",
                detail="Plano e prompt de execução ainda não gerados.",
            )
        )

    can_promote_to_plan = bool(
        plan_text and clean_files and clean_criteria and verify_cmd
    )
    has_contract_failure = not can_promote_to_plan or any(
        c.status == "fail"
        for c in checks
        if c.id in ("target_files", "acceptance_criteria", "verification_command")
    )

    readiness: Literal["ready", "needs_attention", "incomplete"]
    if has_contract_failure:
        readiness = "incomplete"
    elif score >= 80 and not open_questions and not any(c.status == "fail" for c in checks):
        readiness = "ready"
    else:
        readiness = "needs_attention"

    return DevTaskSelfEvaluationResponse(
        score=min(100, max(0, score)),
        readiness=readiness,
        can_promote_to_plan=can_promote_to_plan,
        estimated_tokens=estimate_tokens(exec_text or plan_text or summary_text or instr_text or title),
        checks=checks,
        open_questions=open_questions,
        warnings=warnings,
        evaluated_at=datetime.now(UTC),
    )


async def _try_llm_complete(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    *,
    source_module: str,
    system_prompt: str,
    user_prompt: str,
    assistant_id: uuid.UUID | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Tenta completar via Catálogo AI Gateway (usando Assistente vinculado/escopo) ou ai_chat legacy."""
    connection_id_override: uuid.UUID | None = None
    model_override: str | None = None
    effective_system_prompt = system_prompt
    effective_temperature = 0.2
    effective_max_tokens: int | None = None

    try:
        from src.slices.ai_assistants.service import (
            get_assistant_or_404,
            get_prompt_template_or_404,
            resolve_default_assistant_for_scope,
        )

        assistant = None
        if assistant_id is not None:
            try:
                cand = await get_assistant_or_404(session, workspace_id, assistant_id)
                if cand.is_active:
                    assistant = cand
            except Exception:
                assistant = None
        if assistant is None:
            assistant = await resolve_default_assistant_for_scope(
                session,
                workspace_id,
                "dev_tasks",
            )

        if assistant is not None:
            connection_id_override = assistant.provider_connection_id
            model_override = (assistant.model_override or "").strip() or None
            effective_temperature = (
                assistant.temperature if assistant.temperature is not None else 0.2
            )
            effective_max_tokens = assistant.max_tokens
            asst_prompt = (assistant.system_prompt or "").strip()
            if not asst_prompt and assistant.prompt_template_id is not None:
                try:
                    tpl = await get_prompt_template_or_404(
                        session, workspace_id, assistant.prompt_template_id
                    )
                    asst_prompt = (tpl.content or "").strip()
                except Exception:
                    pass
            if asst_prompt:
                effective_system_prompt = f"{asst_prompt}\n\n---\n{system_prompt}"
    except ImportError:
        pass

    try:
        from src.slices.ai_providers.gateway import chat_complete, resolve_route

        await resolve_route(
            session,
            workspace_id,
            "chat",
            connection_id_override=connection_id_override,
            model_override=model_override,
        )
        gw_res = await chat_complete(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
            source_module=source_module,
            capability="chat",
            messages=[{"role": "user", "content": user_prompt}],
            system_prompt=effective_system_prompt,
            temperature=effective_temperature,
            max_tokens=effective_max_tokens,
            connection_id_override=connection_id_override,
            model_override=model_override,
        )
        content = (gw_res.content or "").strip()
        if content and not content.startswith("**[Resposta Simulada"):
            return content, gw_res.provider_slug, gw_res.model_id
    except ImportError:
        pass
    except Exception as exc:
        logger.debug(f"[DevTasks Interview] Gateway LLM indisponível (fallback determinístico): {exc}")

    if user_id is not None:
        try:
            from src.slices.ai_chat.service import call_llm_provider, get_provider_configs

            ws_cfg, user_cfg = await get_provider_configs(session, workspace_id, user_id)
            cfg = (
                user_cfg
                if user_cfg and user_cfg.is_active and (user_cfg.api_key or "").strip()
                else (ws_cfg if ws_cfg and ws_cfg.is_active and (ws_cfg.api_key or "").strip() else None)
            )
            if cfg is not None and not cfg.api_key.strip().startswith(("sk-demo", "test-")):
                reply = await call_llm_provider(
                    provider=cfg.provider,
                    model=model_override or cfg.model,
                    api_key=cfg.api_key,
                    messages=[{"role": "user", "content": user_prompt}],
                    base_url=cfg.base_url,
                    system_prompt=effective_system_prompt,
                    temperature=effective_temperature,
                )
                clean_reply = (reply or "").strip()
                if clean_reply:
                    return clean_reply, cfg.provider, model_override or cfg.model
        except ImportError:
            pass
        except Exception as exc:
            logger.debug(f"[DevTasks Interview] ai_chat LLM indisponível (fallback determinístico): {exc}")

    return None, None, None


async def _load_task_conversation_messages(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, list[tuple[str, str]]]:
    """Carrega histórico do chat vinculado à DevTask preservando Deletion Test."""
    try:
        from src.slices.ai_chat.models import AiConversation
    except ImportError:
        return None, []

    stmt = select(AiConversation).options(selectinload(AiConversation.messages))
    if conversation_id is not None:
        stmt = stmt.where(
            AiConversation.id == conversation_id,
            AiConversation.workspace_id == workspace_id,
        )
    else:
        stmt = (
            stmt.where(
                AiConversation.workspace_id == workspace_id,
                AiConversation.dev_task_id == task_id,
            )
            .order_by(AiConversation.updated_at.desc())
            .limit(1)
        )

    conv = (await session.execute(stmt)).scalar_one_or_none()
    if conv is None:
        if conversation_id is not None:
            raise AppException(
                message="Conversa de entrevista não encontrada neste workspace.",
                status_code=404,
            )
        return None, []

    if conv.dev_task_id is not None and conv.dev_task_id != task_id:
        raise AppException(
            message="A conversa informada está vinculada a outra tarefa.",
            status_code=400,
        )

    pairs = [
        (m.role, m.content.strip())
        for m in conv.messages
        if m.role in ("user", "assistant") and m.content and m.content.strip()
    ]
    return conv.id, pairs


def _append_bullet(target: list[str], seen: set[str], value: str) -> None:
    clean = re.sub(r"\s+", " ", _strip_bullet_prefix(value)).strip()
    if not clean or _is_placeholder_text(clean):
        return
    clipped = clean[:260].rstrip()
    key = clipped.lower()
    if key not in seen:
        seen.add(key)
        target.append(clipped)


def build_interview_bootstrap_prompt(
    task: DevTask,
    *,
    agent_profile: str,
    cwd: str,
) -> str:
    """Gera prompt bootstrap estilo /grill-me (Momento 1 somente leitura, sem safety-gate)."""
    code = (task.code or task.formatted_number or str(task.id)).strip().upper()
    domain_clean = re.sub(
        r"^dev2?[-.]",
        "",
        (task.domain_target or settings.default_domain).strip(),
    )
    raw_instr = (getattr(task, "instruction", None) or task.description or "").strip()
    prev_summary = (task.interview_summary or "").strip()

    reopen_note: str | None = None
    notes_list = list(getattr(task, "notes", None) or [])
    for note in reversed(notes_list):
        content = (getattr(note, "content", None) or "").strip()
        if not content:
            continue
        if "reaberta" in content.lower() or "homologação" in content.lower():
            reopen_note = content
            break

    lines: list[str] = []
    if agent_profile == "agy":
        lines.append(
            f"/grill-me Conduza a entrevista técnica interativa da tarefa {code} — {task.title}"
        )
    else:
        lines.append(
            f"Entrevista técnica estilo /grill-me para a tarefa {code} — {task.title}"
        )

    lines.extend(
        [
            f"Slice: {task.slice_name or 'core'} | Domínio: {domain_clean} | Diretório DEV: {cwd}",
            "",
            "Regras obrigatórias de Momento 1 (Entrevista — SOMENTE LEITURA):",
            "- Explore o repositório em modo somente leitura antes de perguntar o que o código já responde.",
            "- Faça 1 pergunta curta por vez, sempre com sua recomendação objetiva.",
            "- NÃO edite código, NÃO crie arquivos e NÃO crie marcador safety-gate durante esta entrevista.",
            (
                "- Consolidação híbrida: se o operador aprovar fechar o plano, você pode gravar/fechar '3. Plano' via "
                f"`python3 tools/scripts/dev_tasks.py plan {code}` ou MCP (plan_markdown, target_files, acceptance_criteria, "
                "verification_command, execution_prompt), ou aguardar o operador clicar em 'Compilar' no modal."
            ),
        ]
    )

    if raw_instr:
        lines.extend(["", f"Instrução inicial da tarefa:\n{raw_instr[:1800]}"])
    if prev_summary:
        lines.extend(["", f"Compilação anterior:\n{prev_summary[:1800]}"])
    if reopen_note:
        lines.extend(["", f"Nota prévia de reabertura/homologação:\n{reopen_note[:600]}"])

    return "\n".join(lines).strip()


def _deterministic_compile_interview(
    task: DevTask,
    messages: list[tuple[str, str]],
    additional_notes: str | None,
    *,
    terminal_transcript: str | None = None,
) -> str:
    """Consolida instrução, compilação prévia, chat, terminal TUI e notas nas 12 seções sem perder decisões."""
    existing = parse_compilation_sections(task.interview_summary)
    buckets: dict[str, list[str]] = {k: [] for k in INTERVIEW_SECTION_TITLES}
    seen_map: dict[str, set[str]] = {k: set() for k in INTERVIEW_SECTION_TITLES}

    for key in INTERVIEW_SECTION_TITLES:
        for item in _extract_meaningful_bullets(
            existing.get(key),
            open_questions_mode=(key == "Perguntas em Aberto"),
        ):
            _append_bullet(buckets[key], seen_map[key], item)

    instr = (task.description or "").strip()
    if not buckets["Objetivo"]:
        _append_bullet(buckets["Objetivo"], seen_map["Objetivo"], task.title)
    if instr:
        _append_bullet(buckets["Contexto"], seen_map["Contexto"], instr[:320])

    # Processa apenas linhas relevantes (priorizando operador e sínteses objetivas)
    raw_sources: list[tuple[str, str]] = []
    for role, content in messages:
        if content.startswith("**[Resposta Simulada"):
            continue
        raw_sources.append((role, content))
    if terminal_transcript and terminal_transcript.strip():
        raw_sources.append(("terminal", terminal_transcript.strip()))
    if additional_notes and additional_notes.strip():
        raw_sources.append(("notes", additional_notes.strip()))

    for source_role, block in raw_sources:
        for raw_line in block.splitlines():
            line = _strip_bullet_prefix(raw_line)
            if len(line) < 4 or _is_placeholder_text(line):
                continue
            low = _strip_accents_lower(line)

            # Ignora ruído conversacional curto sem conteúdo técnico
            if low in ("ok", "certo", "entendi", "perfeito", "sim", "nao", "obrigado", "ola", "oi"):
                continue

            matched_section: str | None = None
            explicit_prefix = re.match(r"^([^:]{3,35}):\s*(.+)$", line)
            if explicit_prefix:
                matched_section = _canonical_section_for_heading(explicit_prefix.group(1))
                if matched_section:
                    line = explicit_prefix.group(2).strip()

            if matched_section:
                _append_bullet(buckets[matched_section], seen_map[matched_section], line)
                continue

            if any(k in low for k in ("fora de escopo", "nao inclui", "nao objetivo", "nao fazer", "nunca ")):
                _append_bullet(buckets["Fora de Escopo (Não inclui)"], seen_map["Fora de Escopo (Não inclui)"], line)
            elif any(k in low for k in ("parking lot", "futuro", "proxima fase", "v2", "depois")):
                _append_bullet(buckets["Parking Lot"], seen_map["Parking Lot"], line)
            elif any(k in low for k in ("risco", "cuidado", "atencao", "regressao", "breaking")):
                _append_bullet(buckets["Riscos"], seen_map["Riscos"], line)
            elif any(k in low for k in ("premissa", "prereq", "pre-requisito", "assum")):
                _append_bullet(buckets["Premissas"], seen_map["Premissas"], line)
            elif _FILE_TOKEN_RE.search(line) or _BARE_PATH_RE.search(line) or "arquivo" in low:
                for path_hit in _FILE_TOKEN_RE.findall(line) or _BARE_PATH_RE.findall(line):
                    _append_bullet(buckets["Arquivos e Áreas Afetadas"], seen_map["Arquivos e Áreas Afetadas"], f"`{path_hit}`")
                if not (_FILE_TOKEN_RE.search(line) or _BARE_PATH_RE.search(line)):
                    _append_bullet(buckets["Arquivos e Áreas Afetadas"], seen_map["Arquivos e Áreas Afetadas"], line)
            elif _CMD_LINE_RE.match(line) or any(k in low for k in ("verify.py", "pytest", "vitest", "audit-design")):
                _append_bullet(buckets["Verificação"], seen_map["Verificação"], f"`{line}`" if _CMD_LINE_RE.match(line) else line)
            elif any(k in low for k in ("criterio", "aceite", "deve ", "garantir", "validar", "exigir")):
                _append_bullet(buckets["Critérios de Aceite"], seen_map["Critérios de Aceite"], line)
            elif any(k in low for k in ("decid", "usar ", "manter ", "adotar", "escolh", "aprova")):
                _append_bullet(buckets["Decisões"], seen_map["Decisões"], line)
            elif source_role == "notes" and line.endswith("?"):
                _append_bullet(buckets["Perguntas em Aberto"], seen_map["Perguntas em Aberto"], line)
            elif source_role == "user":
                target_bucket = "Contexto" if line.endswith("?") else "Escopo (Inclui)"
                _append_bullet(buckets[target_bucket], seen_map[target_bucket], line)

    if not buckets["Arquivos e Áreas Afetadas"] and task.target_files:
        for tf in task.target_files:
            _append_bullet(buckets["Arquivos e Áreas Afetadas"], seen_map["Arquivos e Áreas Afetadas"], f"`{tf}`")
    if not buckets["Critérios de Aceite"] and task.acceptance_criteria:
        for ac in task.acceptance_criteria:
            _append_bullet(buckets["Critérios de Aceite"], seen_map["Critérios de Aceite"], ac)
    if not buckets["Verificação"] and task.verification_command:
        _append_bullet(buckets["Verificação"], seen_map["Verificação"], f"`{task.verification_command}`")

    rendered_map: dict[str, str] = {}
    for title in INTERVIEW_SECTION_TITLES:
        items = buckets[title]
        if items:
            rendered_map[title] = "\n".join(f"- {item}" for item in items[:12])
        elif title == "Perguntas em Aberto":
            rendered_map[title] = "- Nenhuma pendência bloqueante registrada."
        else:
            rendered_map[title] = "- A definir."
    return render_compilation_sections(rendered_map)


async def compile_dev_task_interview(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskCompileInterviewRequest,
    *,
    user_id: uuid.UUID | None = None,
) -> DevTaskCompileInterviewResponse:
    """Compila chat vinculado + notas + estado atual da tarefa em documento estruturado (`interview_summary`)."""
    from src.slices.dev_tasks.service import hydrate_dev_tasks_subtasks, resolve_dev_task_by_ref

    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.status != DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message=(
                f"A compilação da entrevista opera no estágio '2. Entrevista' (status atual: '{task.status}')."
            ),
            status_code=400,
        )

    conv_id, messages = await _load_task_conversation_messages(
        session, workspace_id, task.id, req.conversation_id
    )
    terminal_transcript = ""
    if req.terminal_session_id and req.terminal_session_id.strip():
        try:
            from src.slices.terminal.service import get_terminal_session_transcript

            terminal_transcript = await get_terminal_session_transcript(
                workspace_id=workspace_id,
                session_id=req.terminal_session_id.strip(),
            )
        except ImportError:
            terminal_transcript = ""
        except Exception as exc:
            logger.warning("Não foi possível obter transcrição TUI na compilação: %s", exc)
            terminal_transcript = ""

    notes_text = (req.additional_notes or "").strip()
    raw_chat_dump = "\n".join(
        f"[{role}] {content}" for role, content in messages[-24:]
    )
    raw_input_for_metrics = "\n\n".join(
        part
        for part in (
            (task.description or "").strip(),
            raw_chat_dump,
            terminal_transcript,
            notes_text,
        )
        if part
    ) or task.title

    compiled_md: str | None = None
    used_llm = False
    provider_used: str | None = None
    model_used: str | None = None

    if req.use_ai and (
        messages
        or notes_text
        or terminal_transcript
        or (task.description or "").strip()
    ):
        headings_list = "\n".join(f"## {h}" for h in INTERVIEW_SECTION_TITLES)
        system_prompt = (
            "Você é o Compilador de Entrevista do SoftForge. "
            "Sintetize as decisões técnicas de forma ultra-concisa e sem ruído para economizar tokens.\n"
            f"Retorne OBRIGATORIAMENTE Markdown contendo exatamente estas 12 seções:\n{headings_list}"
        )
        user_prompt = (
            f"Tarefa: {task.code} — {task.title} (Slice: {task.slice_name})\n"
            f"Instrução inicial:\n{(task.description or '').strip()[:1500]}\n\n"
            f"Compilação anterior:\n{(task.interview_summary or '').strip()[:1800]}\n\n"
            f"Histórico da entrevista (Chat):\n{raw_chat_dump[:4000]}\n\n"
            f"Transcrição da sessão Terminal TUI:\n{terminal_transcript[:6000]}\n\n"
            f"Notas adicionais:\n{notes_text[:1500]}"
        )
        llm_out, prov, mod = await _try_llm_complete(
            session,
            workspace_id,
            user_id,
            source_module="dev_tasks_interview_compiler",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            assistant_id=task.assistant_id,
        )
        if llm_out:
            parsed = parse_compilation_sections(llm_out)
            filled_count = sum(1 for k in INTERVIEW_SECTION_TITLES if _has_meaningful_content(parsed.get(k)))
            if filled_count >= 3:
                compiled_md = render_compilation_sections(parsed)
                used_llm = True
                provider_used = prov
                model_used = mod

    if compiled_md is None:
        compiled_md = _deterministic_compile_interview(
            task,
            messages,
            notes_text,
            terminal_transcript=terminal_transcript,
        )

    curation = _curation_metrics(raw_input_for_metrics, compiled_md)
    self_eval = evaluate_dev_task_readiness(
        title=task.title,
        instruction=task.description,
        interview_summary=compiled_md,
        plan_markdown=task.plan_markdown,
        target_files=task.target_files,
        acceptance_criteria=task.acceptance_criteria,
        verification_command=task.verification_command,
        execution_prompt=task.execution_prompt,
    )

    if req.save:
        task.interview_summary = compiled_md
        task.self_evaluation = self_eval.model_dump(mode="json")
        task.updated_at = datetime.now(UTC)
        note = DevTaskNote(
            task_id=task.id,
            author="Assistente de Entrevista",
            note_type=DevTaskNoteType.DECISION.value,
            content=(
                f"Compilação da entrevista atualizada (~{curation.compiled_tokens} tokens, "
                f"{len(messages)} msg(s) analisada(s)"
                f"{', com transcrição TUI' if terminal_transcript else ''})."
            ),
        )
        session.add(note)
        await session.flush()
        await session.refresh(task)
        await hydrate_dev_tasks_subtasks(session, workspace_id, [task])
        if task.parent_task_id is None and self_eval.open_questions:
            try:
                from src.slices.dev_tasks.whatsapp_channel import enqueue_dev_task_whatsapp_notification

                await enqueue_dev_task_whatsapp_notification(
                    session,
                    workspace_id,
                    "interview_question",
                    task,
                    extra={"open_questions": self_eval.open_questions},
                )
            except Exception:
                pass

    return DevTaskCompileInterviewResponse(
        task=DevTaskResponse.model_validate(task),
        compiled_markdown=compiled_md,
        conversation_id=conv_id,
        messages_used=len(messages),
        used_llm=used_llm,
        provider=provider_used,
        model=model_used,
        curation=curation,
        self_evaluation=self_eval,
    )


def _deterministic_draft_plan_from_compilation(
    task: DevTask,
    compilation: str,
) -> tuple[str, list[str], list[str], str, str]:
    """Elabora plano, arquivos, critérios, verificação e execution_prompt exclusivamente da Compilação."""
    sections = parse_compilation_sections(compilation)

    obj_items = _extract_meaningful_bullets(sections.get("Objetivo")) or [task.title]
    ctx_items = _extract_meaningful_bullets(sections.get("Contexto"))
    in_scope = _extract_meaningful_bullets(sections.get("Escopo (Inclui)"))
    out_scope = _extract_meaningful_bullets(sections.get("Fora de Escopo (Não inclui)"))
    decisions = _extract_meaningful_bullets(sections.get("Decisões"))
    premises = _extract_meaningful_bullets(sections.get("Premissas"))
    open_q = _extract_meaningful_bullets(
        sections.get("Perguntas em Aberto"),
        open_questions_mode=True,
    )
    risks = _extract_meaningful_bullets(sections.get("Riscos"))
    parking = _extract_meaningful_bullets(sections.get("Parking Lot"))

    target_files = _extract_target_files_from_section(sections.get("Arquivos e Áreas Afetadas"))
    if not target_files:
        target_files = list(task.target_files or []) or [
            f"apps/api/src/slices/{task.slice_name or 'core'}/service.py"
        ]

    criteria = _extract_meaningful_bullets(sections.get("Critérios de Aceite"))
    if not criteria:
        criteria = list(task.acceptance_criteria or []) or [
            f"Atender ao objetivo: {obj_items[0]}",
            "Executar o comando de verificação com código de saída 0 e manter arquitetura de fatias verticais.",
        ]

    verify_cmd = _extract_verification_command_from_section(
        sections.get("Verificação"),
        task.verification_command,
    )

    plan_lines: list[str] = [
        f"# Plano Técnico — {task.code}: {task.title}",
        "",
        "## Objetivo",
        *[f"- {item}" for item in obj_items],
        "",
    ]
    if ctx_items:
        plan_lines.extend(["## Contexto", *[f"- {item}" for item in ctx_items], ""])
    if in_scope:
        plan_lines.extend(["## Escopo (Inclui)", *[f"- {item}" for item in in_scope], ""])
    if out_scope:
        plan_lines.extend(["## Fora de Escopo (Não inclui)", *[f"- {item}" for item in out_scope], ""])
    if decisions:
        plan_lines.extend(["## Decisões Arquiteturais", *[f"- {item}" for item in decisions], ""])
    if premises or risks:
        plan_lines.append("## Premissas e Riscos")
        for p in premises:
            plan_lines.append(f"- Premissa: {p}")
        for r in risks:
            plan_lines.append(f"- Risco: {r}")
        plan_lines.append("")
    if open_q:
        plan_lines.extend(["## Atenção — Perguntas em Aberto", *[f"- {q}" for q in open_q], ""])
    if parking:
        plan_lines.extend(["## Parking Lot (Fora desta Entrega)", *[f"- {p}" for p in parking], ""])

    plan_lines.extend(
        [
            "## Arquivos-Alvo",
            *[f"- `{f}`" for f in target_files],
            "",
            "## Critérios de Aceite",
            *[f"- [ ] {c}" for c in criteria],
            "",
            "## Verificação Determinística",
            "```bash",
            verify_cmd,
            "```",
        ]
    )
    plan_markdown = compact_markdown("\n".join(plan_lines))

    prompt_lines: list[str] = [
        f"[{task.code}] {task.title} | Slice: {task.slice_name} | Domínio: {task.domain_target}",
        f"Objetivo: {' '.join(obj_items[:2])}",
    ]
    if in_scope:
        prompt_lines.append("Escopo: " + "; ".join(in_scope[:5]))
    if out_scope:
        prompt_lines.append("Não alterar / Fora de escopo: " + "; ".join(out_scope[:4]))
    if decisions:
        prompt_lines.append("Decisões fechadas: " + "; ".join(decisions[:5]))
    prompt_lines.append("Arquivos-alvo: " + ", ".join(target_files[:10]))
    prompt_lines.append("Critérios de aceite: " + "; ".join(criteria[:6]))
    prompt_lines.append(f"Guardrail obrigatório: {verify_cmd}")

    execution_prompt = compact_markdown("\n".join(prompt_lines))
    return plan_markdown, target_files, criteria, verify_cmd, execution_prompt


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    elif "{" in text and "}" in text:
        start = text.find("{")
        end = text.rfind("}")
        if end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


async def draft_plan_from_compilation(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskDraftPlanRequest,
    *,
    user_id: uuid.UUID | None = None,
) -> DevTaskDraftPlanResponse:
    """Gera rascunho revisável do plano estritamente a partir da Compilação (`interview_summary`), sem promover status."""
    from src.slices.dev_tasks.service import resolve_dev_task_by_ref

    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    if task.status != DevTaskStatus.INTERVIEW.value:
        raise AppException(
            message=(
                f"A geração de plano assistida exige que a tarefa esteja em '2. Entrevista' (status atual: '{task.status}')."
            ),
            status_code=400,
        )

    compilation = (req.interview_summary if req.interview_summary is not None else task.interview_summary or "").strip()
    if len(compilation) < 10:
        raise AppException(
            message="Preencha ou compile a aba Compilação antes de gerar o plano.",
            status_code=400,
        )

    used_llm = False
    provider_used: str | None = None
    model_used: str | None = None

    plan_markdown = ""
    target_files: list[str] = []
    acceptance_criteria: list[str] = []
    verification_command = ""
    execution_prompt = ""

    if req.use_ai:
        system_prompt = (
            "Você gera planos técnicos do SoftForge ESTRITAMENTE a partir do documento de Compilação fornecido.\n"
            "Responda APENAS um JSON válido com as chaves:\n"
            "- plan_markdown (string Markdown estruturada)\n"
            "- target_files (array de strings com caminhos)\n"
            "- acceptance_criteria (array de strings objetivas)\n"
            "- verification_command (string de comando único)\n"
            "- execution_prompt (string enxuta e curada de instrução para o agente executor)"
        )
        user_prompt = (
            f"Tarefa: {task.code} — {task.title} (Slice: {task.slice_name}, Domínio: {task.domain_target})\n\n"
            f"Compilação da Entrevista (fonte única):\n{compilation[:6000]}"
        )
        llm_raw, prov, mod = await _try_llm_complete(
            session,
            workspace_id,
            user_id,
            source_module="dev_tasks_plan_generator",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            assistant_id=task.assistant_id,
        )
        parsed = _extract_json_object(llm_raw) if llm_raw else None
        if parsed and isinstance(parsed.get("plan_markdown"), str) and parsed["plan_markdown"].strip():
            raw_files = parsed.get("target_files")
            raw_crit = parsed.get("acceptance_criteria")
            raw_cmd = parsed.get("verification_command")
            raw_exec = parsed.get("execution_prompt")
            if (
                isinstance(raw_files, list)
                and any(str(x).strip() for x in raw_files)
                and isinstance(raw_crit, list)
                and any(str(x).strip() for x in raw_crit)
                and isinstance(raw_cmd, str)
                and raw_cmd.strip()
            ):
                plan_markdown = compact_markdown(parsed["plan_markdown"])
                target_files = [str(x).strip() for x in raw_files if str(x).strip()]
                acceptance_criteria = [str(x).strip() for x in raw_crit if str(x).strip()]
                verification_command = raw_cmd.strip()[:500]
                execution_prompt = compact_markdown(
                    str(raw_exec).strip()
                    if isinstance(raw_exec, str) and raw_exec.strip()
                    else f"[{task.code}] {task.title}\nArquivos: {', '.join(target_files)}\nGuardrail: {verification_command}"
                )
                used_llm = True
                provider_used = prov
                model_used = mod

    if not used_llm:
        (
            plan_markdown,
            target_files,
            acceptance_criteria,
            verification_command,
            execution_prompt,
        ) = _deterministic_draft_plan_from_compilation(task, compilation)

    curation = _curation_metrics(compilation, execution_prompt)
    self_eval = evaluate_dev_task_readiness(
        title=task.title,
        instruction=task.description,
        interview_summary=compilation,
        plan_markdown=plan_markdown,
        target_files=target_files,
        acceptance_criteria=acceptance_criteria,
        verification_command=verification_command,
        execution_prompt=execution_prompt,
    )

    return DevTaskDraftPlanResponse(
        plan_markdown=plan_markdown,
        target_files=target_files,
        acceptance_criteria=acceptance_criteria,
        verification_command=verification_command,
        execution_prompt=execution_prompt,
        used_llm=used_llm,
        provider=provider_used,
        model=model_used,
        curation=curation,
        self_evaluation=self_eval,
    )


async def self_evaluate_dev_task(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskSelfEvaluateRequest,
) -> DevTaskSelfEvaluationResponse:
    """Executa e opcionalmente persiste autoavaliação da prontidão do plano/prompt."""
    from src.slices.dev_tasks.service import resolve_dev_task_by_ref

    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    summary = req.interview_summary if req.interview_summary is not None else task.interview_summary
    plan_md = req.plan_markdown if req.plan_markdown is not None else task.plan_markdown
    files = req.target_files if req.target_files is not None else task.target_files
    criteria = req.acceptance_criteria if req.acceptance_criteria is not None else task.acceptance_criteria
    verify_cmd = req.verification_command if req.verification_command is not None else task.verification_command
    exec_prompt = req.execution_prompt if req.execution_prompt is not None else task.execution_prompt

    result = evaluate_dev_task_readiness(
        title=task.title,
        instruction=task.description,
        interview_summary=summary,
        plan_markdown=plan_md,
        target_files=files,
        acceptance_criteria=criteria,
        verification_command=verify_cmd,
        execution_prompt=exec_prompt,
    )

    if req.persist:
        task.self_evaluation = result.model_dump(mode="json")
        task.updated_at = datetime.now(UTC)
        await session.flush()

    return result


async def answer_open_question(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    task_id: uuid.UUID | str | int,
    req: DevTaskAnswerQuestionRequest,
    *,
    user_id: uuid.UUID | None = None,
    default_author: str | None = None,
) -> DevTaskAnswerQuestionResponse:
    """Registra resposta de ADMIN a uma pergunta em aberto, move para Decisões e recompila."""
    from src.slices.dev_tasks.service import reopen_interview_dev_task, resolve_dev_task_by_ref

    task = await resolve_dev_task_by_ref(session, workspace_id, task_id)
    current_status = normalize_dev_task_status(task.status) or task.status
    if current_status not in _ANSWERABLE_STATUSES:
        raise AppException(
            message=(
                f"Não é possível responder perguntas em aberto no estágio '{task.status}'. "
                "Estágios permitidos: interview, planned, blocked, review."
            ),
            status_code=400,
        )

    sections = parse_compilation_sections(task.interview_summary)
    raw_open_lines = [
        line for line in (sections.get("Perguntas em Aberto") or "").splitlines() if line.strip()
    ]
    target_norm = _strip_accents_lower(_strip_bullet_prefix(req.question))

    matched_idx: int | None = None
    matched_question = ""
    for idx, raw_line in enumerate(raw_open_lines):
        cleaned_line = _strip_bullet_prefix(raw_line)
        if _is_placeholder_question(cleaned_line) or _is_answered_question(cleaned_line):
            continue
        cand_norm = _strip_accents_lower(cleaned_line)
        if (
            cand_norm == target_norm
            or (len(target_norm) >= 3 and target_norm in cand_norm)
            or (len(cand_norm) >= 8 and cand_norm in target_norm)
        ):
            matched_idx = idx
            matched_question = cleaned_line
            break

    if matched_idx is None:
        raise AppException(
            message="Pergunta em aberto não encontrada na Compilação desta tarefa.",
            status_code=404,
        )

    author_label = (req.author or "").strip() or (default_author or "").strip() or "Operador"

    if current_status == DevTaskStatus.PLANNED.value:
        task = await reopen_interview_dev_task(
            session=session,
            workspace_id=workspace_id,
            task_id=task.id,
            req=DevTaskReopenInterview(
                reason="Pergunta em aberto respondida",
                author=author_label,
            ),
        )
    elif current_status in (DevTaskStatus.BLOCKED.value, DevTaskStatus.REVIEW.value):
        task.status = DevTaskStatus.INTERVIEW.value
        task.terminal_session_id = None
        task.updated_at = datetime.now(UTC)
        reopen_note = DevTaskNote(
            task_id=task.id,
            author=author_label,
            note_type=DevTaskNoteType.DECISION.value,
            content=(
                f"Entrevista reaberta a partir de '{current_status}' para '2. Entrevista' "
                "após resposta a pergunta em aberto (plano preservado)."
            ),
        )
        session.add(reopen_note)

    remaining_lines = [line for idx, line in enumerate(raw_open_lines) if idx != matched_idx]
    remaining_meaningful = _extract_meaningful_bullets(
        "\n".join(remaining_lines),
        open_questions_mode=True,
    )
    sections["Perguntas em Aberto"] = (
        "\n".join(f"- {q}" for q in remaining_meaningful)
        if remaining_meaningful
        else "- Nenhuma pendência bloqueante registrada."
    )

    today_str = datetime.now(UTC).strftime("%Y-%m-%d")
    suffix = f" ({author_label}, {today_str})"
    clean_answer = re.sub(r"\s+", " ", req.answer).strip()
    base_decision = f"Pergunta: {matched_question} — Resposta: {clean_answer}{suffix}"
    if len(base_decision) > 260:
        prefix_fixed = "Pergunta: "
        mid_fixed = f"… — Resposta: {clean_answer}{suffix}"
        max_q = max(12, 260 - len(prefix_fixed) - len(mid_fixed))
        decision_line = f"{prefix_fixed}{matched_question[:max_q].rstrip()}{mid_fixed}"[:260].rstrip()
    else:
        decision_line = base_decision

    existing_decisions = _extract_meaningful_bullets(sections.get("Decisões"))
    if decision_line.lower() not in {d.lower() for d in existing_decisions}:
        existing_decisions.append(decision_line)
    sections["Decisões"] = "\n".join(f"- {d}" for d in existing_decisions)

    task.interview_summary = render_compilation_sections(sections)
    task.updated_at = datetime.now(UTC)
    answer_note = DevTaskNote(
        task_id=task.id,
        author=author_label,
        note_type=DevTaskNoteType.DECISION.value,
        content=f"Pergunta em aberto respondida: {decision_line}",
    )
    session.add(answer_note)
    await session.flush()

    compile_res = await compile_dev_task_interview(
        session=session,
        workspace_id=workspace_id,
        task_id=task.id,
        req=DevTaskCompileInterviewRequest(
            additional_notes=f"Decisões: {decision_line}",
            use_ai=False,
            save=True,
        ),
        user_id=user_id,
    )

    return DevTaskAnswerQuestionResponse(
        task=compile_res.task,
        compilation_markdown=compile_res.compiled_markdown,
        self_evaluation=compile_res.self_evaluation,
        answered_question=matched_question,
    )
