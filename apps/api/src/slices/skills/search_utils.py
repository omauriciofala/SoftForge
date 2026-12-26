"""Utilitários puros e independentes do Skills Hub (embeddings, frontmatter, paths e digest SHA-256)."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from typing import Any

EMBEDDING_DIMENSIONS = 1536


def _extract_frontmatter_block(raw: str) -> str | None:
    """Extrai o conteúdo interno do bloco YAML frontmatter `--- ... ---` em tempo linear O(n)."""
    lines = raw.splitlines()
    if not lines or lines[0].strip(" \t\r") != "---":
        return None
    for idx in range(1, len(lines)):
        if lines[idx].strip(" \t\r") == "---":
            return "\n".join(lines[1:idx])
    return None


def slugify_kebab(raw: str, fallback: str = "skill") -> str:
    """Converte um texto arbitrário em slug kebab-case seguro para URLs e endpoints MCP."""
    norm = unicodedata.normalize("NFKD", (raw or "").strip())
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", ascii_str).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned[:100] or fallback


def generate_skill_embedding(text: str, dim: int = EMBEDDING_DIMENSIONS) -> list[float]:
    """Gera vetor L2 normalizado determinístico para busca semântica com pgvector (zero dependência externa)."""
    words = re.findall(r"\w+", (text or "").lower())
    if not words:
        vec = [0.0] * dim
        vec[0] = 1.0
        return vec

    vec = [0.0] * dim
    for word in words:
        h = int(hashlib.sha256(word.encode("utf-8")).hexdigest(), 16)
        vec[h % dim] += 5.0
        for i in range(len(word) - 2):
            h_tri = int(hashlib.md5(word[i : i + 3].encode("utf-8")).hexdigest(), 16)
            vec[h_tri % dim] += 0.5

    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        return [round(x / norm, 6) for x in vec]
    vec[0] = 1.0
    return vec


def calculate_cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Calcula similaridade normalizada [0.0..1.0] para fallback em memória/SQLite."""
    dot = sum(a * b for a, b in zip(v1, v2, strict=False))
    dist = max(0.0, min(2.0, 1.0 - float(dot)))
    return round(max(0.0, 1.0 - (dist / 2.0)), 4)


def parse_skill_frontmatter(skill_md: str) -> dict[str, Any]:
    """Extrai campos básicos do bloco YAML frontmatter de um SKILL.md (`name`, `description`, `tags`, `version`)."""
    raw = (skill_md or "").lstrip("\ufeff")
    block = _extract_frontmatter_block(raw)
    if block is None:
        return {}
    lines = block.splitlines()
    data: dict[str, Any] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if ":" not in line or line.startswith((" ", "\t")):
            i += 1
            continue

        key, val = line.split(":", 1)
        key = key.strip().lower()
        val = val.strip()

        if val in (">-", ">", "|-", "|"):
            buf: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                if lines[i].strip():
                    buf.append(lines[i].strip())
                i += 1
            data[key] = " ".join(buf).strip()
            continue

        if key == "tags":
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1]
                data["tags"] = [
                    p.strip().strip("\"'")
                    for p in inner.split(",")
                    if p.strip().strip("\"'")
                ]
            elif not val:
                tag_items: list[str] = []
                i += 1
                while i < len(lines) and re.match(r"^\s*-\s+", lines[i]):
                    tag_val = re.sub(r"^\s*-\s+", "", lines[i]).strip().strip("\"'")
                    if tag_val:
                        tag_items.append(tag_val)
                    i += 1
                data["tags"] = tag_items
                continue
            else:
                data["tags"] = [t.strip().strip("\"'") for t in val.split(",") if t.strip()]
            i += 1
            continue

        data[key] = val.strip("\"'")
        i += 1

    return data


def _yaml_quote(text: str) -> str:
    clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())
    escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def ensure_skill_frontmatter(
    slug: str,
    name: str,
    description: str,
    skill_md: str,
    tags: list[str] | None = None,
    version: str | None = None,
) -> str:
    """Garante que o SKILL.md possua bloco YAML frontmatter válido no padrão agentskills.io."""
    raw = (skill_md or "").lstrip("\ufeff").strip()
    if _extract_frontmatter_block(raw) is not None:
        return raw + "\n"

    fm_lines = [
        "---",
        f"name: {slugify_kebab(slug or name)}",
        f"description: {_yaml_quote(description or name)}",
    ]
    if version:
        fm_lines.append(f"version: {_yaml_quote(version)}")
    if tags:
        clean_tags = [t.strip() for t in tags if t and t.strip()]
        if clean_tags:
            quoted_tags = ", ".join(_yaml_quote(t) for t in clean_tags[:20])
            fm_lines.append(f"tags: [{quoted_tags}]")
    fm_lines.append("---")

    body = raw if raw else f"# {name or slug}\n\n{description or ''}".strip()
    return "\n".join(fm_lines) + "\n\n" + body + "\n"


def normalize_relative_skill_path(raw_path: str) -> str:
    """Normaliza e valida um caminho relativo seguro dentro de uma skill (anti path-traversal)."""
    cleaned = (raw_path or "").replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")

    if not cleaned or len(cleaned) > 255:
        raise ValueError("Caminho do arquivo inválido ou vazio.")
    if any(ord(ch) < 32 for ch in cleaned):
        raise ValueError("Caminho do arquivo contém caracteres de controle inválidos.")
    if ":" in cleaned.split("/", 1)[0]:
        raise ValueError("Caminho absoluto com prefixo de drive não é permitido.")

    parts = [p for p in cleaned.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise ValueError("Travessia de diretório ('..') não é permitida.")

    normalized = "/".join(parts)
    if normalized.lower() == "skill.md":
        raise ValueError("SKILL.md deve ser editado no campo principal da skill.")
    return normalized


def compute_skill_digest(skill_md: str, files: list[tuple[str, str]]) -> str:
    """Calcula hash SHA-256 determinístico considerando SKILL.md e todos os arquivos anexos."""
    hasher = hashlib.sha256()
    hasher.update(b"SKILL.md\0")
    hasher.update((skill_md or "").encode("utf-8"))
    hasher.update(b"\0")
    for path, file_sha in sorted(files, key=lambda pair: pair[0]):
        hasher.update(path.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(file_sha.encode("utf-8"))
        hasher.update(b"\0")
    return hasher.hexdigest()
