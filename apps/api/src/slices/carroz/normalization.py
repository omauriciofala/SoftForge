from __future__ import annotations

_BRAND_CANONICAL_ALIASES: dict[str, str] = {
    "CITROEN": "CITROËN",
    "CITROËN": "CITROËN",
    "MERCEDES": "MERCEDES-BENZ",
    "MERCEDES-BENZ": "MERCEDES-BENZ",
}


def normalize_vehicle_brand(raw: str) -> str:
    """Normaliza marca do veículo em MAIÚSCULAS preservando acentos e aliases canônicos."""
    clean = " ".join((raw or "").strip().split()).upper()
    if not clean:
        return ""
    return _BRAND_CANONICAL_ALIASES.get(clean, clean)[:80]


def normalize_vehicle_model(raw: str) -> str:
    """Normaliza modelo do veículo em MAIÚSCULAS preservando acentos."""
    return " ".join((raw or "").strip().split()).upper()[:120]


def normalize_vehicle_version(raw: str | None) -> str | None:
    """Normaliza versão do veículo em MAIÚSCULAS preservando acentos."""
    if raw is None:
        return None
    clean = " ".join(raw.strip().split()).upper()[:160]
    return clean or None
