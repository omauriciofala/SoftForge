"""Extratores HTTP determinísticos para Vitrines Externas do módulo Carroz.

Permite captar catálogos de plataformas conhecidas (`autocerto`, `autoconf`, `multipla`)
diretamente no Worker Arq sem ocupar a fila serial de agentes de IA.
Respeita estritamente proteções WAF/CAPTCHA (nunca tenta burlar/contornar).
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

HTTP_SUPPORTED_PLATFORMS = frozenset({"autocerto", "autoconf", "multipla"})

_FORBIDDEN_HOST_SUFFIXES = (".internal", ".local", ".localhost", ".lan", ".home")
_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_IGNORED_PHOTO_MARKERS = (
    "logo.",
    "favicon",
    "/fav.",
    "whatsapp",
    "sprite",
    "social-share",
    "/fabricantes/",
    "static.autocerto.com",
    "static.autoconf.com.br",
    "/partners/",
    "facebook.com/tr",
    "assets.autoconf.net.br/sites/",
    "/images/icons/",
    "/assets/img/",
    "embreve",
    "em-breve",
    "em_breve",
    "sem-foto",
    "sem_foto",
    "semfoto",
    "no-photo",
    "nophoto",
    "placeholder",
    "vehicle-placeholder",
)

_PRICE_RE = re.compile(r"R\$\s*([\d.]+)(?:,(\d{2}))?", re.IGNORECASE)
_YEAR_PAIR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\s*/\s*(19\d{2}|20[0-3]\d)\b")
_YEAR_SINGLE_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
_KM_RE = re.compile(r"\b([\d.]{1,9})\s*km\b", re.IGNORECASE)
_TEL_RE = re.compile(r"tel:(\+?\d[\d\s().-]{7,20})", re.IGNORECASE)
_MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", re.IGNORECASE)
_IG_RE = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,60})", re.IGNORECASE)
_PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp")

_COMMON_BRANDS = (
    "ALFA ROMEO",
    "ASTON MARTIN",
    "AUDI",
    "BMW",
    "BYD",
    "CAOA CHERY",
    "CHERY",
    "CHEVROLET",
    "CHRYSLER",
    "CITROEN",
    "CITROËN",
    "DODGE",
    "FERRARI",
    "FIAT",
    "FORD",
    "GWM",
    "HONDA",
    "HYUNDAI",
    "IVECO",
    "JAC",
    "JAGUAR",
    "JEEP",
    "KIA",
    "LAND ROVER",
    "LEXUS",
    "LIFAN",
    "MERCEDES-BENZ",
    "MERCEDES",
    "MINI",
    "MITSUBISHI",
    "NISSAN",
    "PEUGEOT",
    "PORSCHE",
    "RAM",
    "RENAULT",
    "SCANIA",
    "SUZUKI",
    "TOYOTA",
    "TROLLER",
    "VOLKSWAGEN",
    "VW",
    "VOLVO",
    "YAMAHA",
)
_SORTED_BRANDS = tuple(sorted(_COMMON_BRANDS, key=len, reverse=True))


class WafBlockedError(RuntimeError):
    """Indica bloqueio explícito por WAF, Cloudflare Turnstile, AWS WAF ou CAPTCHA."""


class FallbackToAgentRequired(RuntimeError):
    """Indica que o parser HTTP não conseguiu extrair catálogo e deve acionar o Agêntico."""


class FeedExtractionError(RuntimeError):
    """Indica falha determinística ao ler ou interpretar feed oficial XML/JSON."""


@dataclass
class ExtractedStoreMetadata:
    name: str | None = None
    whatsapp: str | None = None
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    state: str | None = None
    address: str | None = None
    instagram_url: str | None = None


@dataclass
class ExtractedVehicleItem:
    external_id: str
    brand: str
    model: str
    version: str | None = None
    manufacture_year: int | None = None
    model_year: int | None = None
    asking_price_cents: int = 0
    mileage_km: int = 0
    color: str | None = None
    fuel: str | None = None
    transmission: str | None = None
    vehicle_type: str = "carros"
    external_url: str | None = None
    description: str | None = None
    photo_urls: list[str] = field(default_factory=list)
    plate: str | None = None
    external_seller_name: str | None = None
    external_seller_contact: str | None = None
    external_seller_type: str | None = None
    external_location: str | None = None


@dataclass
class OlxExtractionStats:
    """Telemetria de captação e filtragem na extração da Vitrine OLX."""

    raw_ads_found: int = 0
    filtered_professional: int = 0
    filtered_out_of_region: int = 0
    pages_parsed: int = 0
    sample_locations: list[str] = field(default_factory=list)


@dataclass
class ExtractedCatalogResult:
    store: ExtractedStoreMetadata
    vehicles: list[ExtractedVehicleItem]
    final_url: str


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_http_url(url: str, *, max_len: int = 500) -> str:
    """Valida URL HTTP/HTTPS pública contra SSRF antes de executar GET."""
    candidate = (url or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise FallbackToAgentRequired(f"URL inválida para extrator HTTP: {url}")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost" or hostname.endswith(_FORBIDDEN_HOST_SUFFIXES):
        raise FallbackToAgentRequired("URL bloqueada pela política anti-SSRF.")

    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_forbidden_ip(ip_literal):
            raise FallbackToAgentRequired("Endereço IP interno bloqueado pela política anti-SSRF.")
    else:
        try:
            for info in socket.getaddrinfo(hostname, None):
                raw_ip = info[4][0]
                if not raw_ip:
                    continue
                resolved = ipaddress.ip_address(str(raw_ip).split("%")[0])
                if _is_forbidden_ip(resolved):
                    raise FallbackToAgentRequired("DNS resolve para endereço interno bloqueado.")
        except socket.gaierror:
            pass
    return candidate[:max_len]


def detect_waf_block(status_code: int, headers: Mapping[str, str], html: str) -> str | None:
    """Detecta proteção WAF/anti-bot sem tentar burlá-la."""
    lower_headers = {str(k).lower(): str(v) for k, v in headers.items()}
    if status_code == 202 and lower_headers.get("x-amzn-waf-action"):
        return (
            "Site protegido por AWS WAF (challenge). Use Importação Assistida "
            "colando o HTML/JSON do navegador."
        )
    if lower_headers.get("cf-mitigated", "").lower() == "challenge":
        return (
            "Site protegido por Cloudflare Challenge. Use Importação Assistida "
            "colando o HTML/JSON do navegador."
        )

    snippet = (html or "")[:12000].lower()
    markers = (
        "cf-challenge",
        "challenges.cloudflare.com/turnstile",
        "attention required! | cloudflare",
        "just a moment...",
        "aws-waf",
        "g-recaptcha",
        "hcaptcha",
        "incapsula incident",
        "sucuri website firewall",
    )
    if status_code in (403, 429, 503):
        if any(m in snippet for m in markers) or "cloudflare" in lower_headers.get("server", "").lower():
            return (
                f"Site protegido por WAF/anti-bot (HTTP {status_code}). "
                "Use Importação Assistida colando o HTML/JSON do navegador."
            )
    elif any(m in snippet for m in ("cf-challenge", "just a moment...", "challenges.cloudflare.com/turnstile")):
        return (
            "Página bloqueada por desafio anti-bot (Turnstile/Cloudflare). "
            "Use Importação Assistida colando o HTML/JSON do navegador."
        )
    return None


def _is_valid_photo_url(url: str) -> bool:
    lower = (url or "").strip().lower()
    if not lower.startswith(("http://", "https://")):
        return False
    if lower.endswith(".svg") or ".svg?" in lower:
        return False
    parsed_path = (urlparse(lower).path or "").rstrip("/")
    if parsed_path.endswith("/fotos") or not parsed_path:
        return False
    return not any(marker in lower for marker in _IGNORED_PHOTO_MARKERS)


def _strip_tags(fragment: str) -> str:
    txt = re.sub(r"<[^<>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", unescape(txt)).strip()


def _iter_http_url_tokens(html: str) -> Iterable[str]:
    for raw_tok in re.split(r"[\"'<>\s]+", html or ""):
        if "http" not in raw_tok and "HTTP" not in raw_tok:
            continue
        low = raw_tok.lower()
        idx = low.find("http://")
        if idx < 0:
            idx = low.find("https://")
        if idx < 0:
            continue
        cand = unescape(raw_tok[idx:]).rstrip("),;\\")
        if cand:
            yield cand


def extract_autocerto_photo_urls(html: str) -> list[str]:
    """Extrai URLs de fotos AutoCerto em tempo linear O(n) validando host via urlparse."""
    out: list[str] = []
    for cand in _iter_http_url_tokens(html):
        try:
            parsed = urlparse(cand)
        except ValueError:
            continue
        host = (parsed.hostname or "").lower()
        if not (host == "autocerto.com" or host.endswith(".autocerto.com")):
            continue
        path = parsed.path or ""
        low_path = path.lower()
        if not low_path.endswith(_PHOTO_EXTS):
            continue
        fotos_idx = low_path.find("/fotos/")
        if fotos_idx < 0:
            continue
        segs = [s for s in path[fotos_idx + 7 :].split("/") if s]
        if len(segs) >= 3 and segs[0].isdigit() and segs[1].isdigit():
            out.append(cand)
    return out


def extract_carro57_photo_urls(html: str) -> list[str]:
    """Extrai URLs de fotos Carro57 em tempo linear O(n) validando host via urlparse."""
    out: list[str] = []
    for cand in _iter_http_url_tokens(html):
        try:
            parsed = urlparse(cand)
        except ValueError:
            continue
        host = (parsed.hostname or "").lower()
        if not (host == "carro57.com.br" or host.endswith(".carro57.com.br")):
            continue
        path = (parsed.path or "").lower()
        if path.endswith(_PHOTO_EXTS) and len(path) > 1:
            out.append(cand)
    return out


def _extract_whatsapp_from_html(html: str) -> str | None:
    """Extrai número WhatsApp de links wa.me/ ou api.whatsapp.com/send em tempo linear O(n)."""
    for raw_tok in re.split(r"[\"'<>\s]+", html or ""):
        if not raw_tok:
            continue
        tok = unescape(raw_tok)
        low = tok.lower()
        wa_idx = low.find("wa.me/")
        if wa_idx >= 0:
            tail = tok[wa_idx + 6 :].split("?", 1)[0].split("/", 1)[0].strip()
            m = re.match(r"^\+?(\d{10,15})", tail)
            if m:
                return m.group(1)
        api_idx = low.find("api.whatsapp.com/send?")
        if api_idx >= 0:
            query_str = tok[api_idx + len("api.whatsapp.com/send?") :].split("#", 1)[0]
            for phone_val in parse_qs(query_str).get("phone", []):
                m = re.match(r"^\+?(\d{10,15})", phone_val.strip())
                if m:
                    return m.group(1)
    return None


class _ScriptBlockExtractor(HTMLParser):
    """Extrai conteúdo textual de blocos <script> por type ou id em passagem única O(n)."""

    def __init__(
        self,
        *,
        script_type: str | None = None,
        script_id: str | None = None,
    ) -> None:
        super().__init__()
        self._target_type = script_type.lower() if script_type else None
        self._target_id = script_id.lower() if script_id else None
        self._capturing = False
        self._chunks: list[str] = []
        self.blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "script":
            return
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        if self._target_type is not None and attr_map.get("type", "").lower() != self._target_type:
            return
        if self._target_id is not None and attr_map.get("id", "").lower() != self._target_id:
            return
        self._capturing = True
        self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._capturing and data:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._capturing:
            self.blocks.append("".join(self._chunks))
            self._capturing = False
            self._chunks = []


def _extract_script_blocks(
    html: str,
    *,
    script_type: str | None = None,
    script_id: str | None = None,
) -> list[str]:
    parser = _ScriptBlockExtractor(script_type=script_type, script_id=script_id)
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        pass
    return parser.blocks


class _ImgSrcExtractor(HTMLParser):
    """Extrai URLs de imagens (data-src/data-lazy/data-original/src) em passagem linear O(n)."""

    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "img":
            return
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        for key in ("data-src", "data-lazy", "data-original", "src"):
            val = attr_map.get(key, "")
            if val:
                self.urls.append(val)
                break


def _extract_img_srcs_from_html(html: str) -> list[str]:
    parser = _ImgSrcExtractor()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        pass
    return parser.urls


def _parse_price_cents(text: str) -> int:
    m = _PRICE_RE.search(text or "")
    if not m:
        return 0
    integer_part = m.group(1).replace(".", "")
    cents_part = m.group(2) or "00"
    if not integer_part.isdigit():
        return 0
    return int(integer_part) * 100 + int(cents_part)


def _parse_years(text: str) -> tuple[int | None, int | None]:
    m_pair = _YEAR_PAIR_RE.search(text or "")
    if m_pair:
        return int(m_pair.group(1)), int(m_pair.group(2))
    m_single = _YEAR_SINGLE_RE.search(text or "")
    if m_single:
        yr = int(m_single.group(1))
        return yr, yr
    return None, None


def _parse_km(text: str) -> int:
    m = _KM_RE.search(text or "")
    if not m:
        return 0
    digits = m.group(1).replace(".", "")
    return int(digits) if digits.isdigit() else 0


def _split_brand_model_version(raw_title: str) -> tuple[str, str, str | None]:
    clean = re.sub(r"\s+", " ", (raw_title or "").strip())
    if not clean:
        return "", "", None
    upper = clean.upper()
    for brand in _SORTED_BRANDS:
        if upper == brand or upper.startswith(f"{brand} "):
            norm_brand = "VOLKSWAGEN" if brand == "VW" else brand
            remainder = clean[len(brand) :].strip(" -|/")
            if not remainder:
                return norm_brand, norm_brand, None
            parts = remainder.split(" ", 1)
            model = parts[0].strip()
            version = parts[1].strip() if len(parts) > 1 else None
            return norm_brand, model, version or None
    tokens = clean.split(" ")
    if len(tokens) == 1:
        return tokens[0].upper(), tokens[0].upper(), None
    brand = tokens[0].upper()
    model = tokens[1].upper()
    version = " ".join(tokens[2:]).strip() or None
    return brand, model, version


def _extract_id_from_url(url: str, fallback_text: str) -> str:
    parsed = urlparse(url or "")
    path_parts = [p for p in parsed.path.split("/") if p]
    if len(path_parts) >= 2 and path_parts[-1].lower() in ("detalhes", "details") and path_parts[-2].isdigit():
        return path_parts[-2][:160]
    if path_parts:
        candidate = path_parts[-1]
        html_id_match = re.search(r"-(\d{4,})\.html?$", candidate, re.IGNORECASE)
        if html_id_match:
            return html_id_match.group(1)[:160]
        if candidate.isdigit():
            return candidate[:160]
        if len(candidate) >= 2:
            return candidate[:160]
    digits = re.findall(r"\d+", url or "")
    if digits:
        return "-".join(digits[-2:])[:160]
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (fallback_text or "item").lower()).strip("-")
    return (slug or "item")[:160]


class _MetaTagParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self._in_title = False
        self.title_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        if tag == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").lower()
            val = attr_map.get("content", "")
            if key and val and key not in self.meta:
                self.meta[key] = val
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and data:
            self.title_chunks.append(data)


def extract_store_metadata_from_html(html: str, page_url: str) -> ExtractedStoreMetadata:
    """Extrai dados privados da garagem a partir de metadados HTML e links públicos."""
    _ = page_url
    parser = _MetaTagParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass

    raw_name = (
        parser.meta.get("og:site_name")
        or parser.meta.get("application-name")
        or "".join(parser.title_chunks).strip()
        or parser.meta.get("og:title")
        or ""
    )
    clean_name = re.split(r"\s+[|\-–]\s+(?:Estoque|Ve[ií]culos|Multimarcas|Home)", raw_name, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    clean_name = unescape(clean_name)[:160] or None

    raw_wa = _extract_whatsapp_from_html(html or "")
    whatsapp = re.sub(r"\D", "", raw_wa)[:20] if raw_wa else None

    tel_match = _TEL_RE.search(html or "")
    phone = re.sub(r"[^\d+]", "", tel_match.group(1))[:20] if tel_match else None
    if not phone and whatsapp:
        phone = whatsapp

    email_match = _MAILTO_RE.search(html or "")
    email = email_match.group(1).strip().lower()[:255] if email_match else None
    if email and email.endswith(("example.com", "seuemail.com")):
        email = None

    ig_match = _IG_RE.search(html or "")
    instagram_url = None
    if ig_match:
        handle = ig_match.group(1).strip("/")
        if handle and handle.lower() not in ("p", "reel", "explore", "accounts"):
            instagram_url = f"https://www.instagram.com/{handle}/"

    city: str | None = None
    state: str | None = None
    city_state_match = re.search(
        r"\b([A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-zA-Záéíóúâêôãõç\s]{2,40})\s*[-/]\s*(AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO)\b",
        _strip_tags(html[:25000]),
    )
    if city_state_match:
        city = city_state_match.group(1).strip()[:120]
        state = city_state_match.group(2).strip().upper()[:10]

    return ExtractedStoreMetadata(
        name=clean_name,
        whatsapp=whatsapp,
        phone=phone,
        email=email,
        city=city,
        state=state,
        instagram_url=instagram_url,
    )


def _extract_from_json_ld(html: str, page_url: str) -> list[ExtractedVehicleItem]:
    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    for raw_block in _extract_script_blocks(html or "", script_type="application/ld+json"):
        raw_json = raw_block.strip()
        if not raw_json:
            continue
        try:
            parsed = json.loads(raw_json)
        except Exception:
            continue
        nodes: list[dict[str, Any]] = []
        queue: list[Any] = [parsed]
        while queue:
            cur = queue.pop(0)
            if isinstance(cur, list):
                queue.extend(cur)
            elif isinstance(cur, dict):
                item_list = cur.get("itemListElement")
                if isinstance(item_list, list):
                    for elem in item_list:
                        if isinstance(elem, dict) and isinstance(elem.get("item"), dict):
                            queue.append(elem["item"])
                        else:
                            queue.append(elem)
                t_raw = cur.get("@type")
                t_list = t_raw if isinstance(t_raw, list) else [t_raw]
                if any(str(t) in ("Vehicle", "Car", "Motorcycle", "Product") for t in t_list):
                    nodes.append(cur)

        for node in nodes:
            name = str(node.get("name") or node.get("model") or "").strip()
            brand_val = node.get("brand")
            brand_str = (
                str(brand_val.get("name") or "") if isinstance(brand_val, dict) else str(brand_val or "")
            ).strip()
            if brand_str and name and not name.upper().startswith(brand_str.upper()):
                full_title = f"{brand_str} {name}"
            else:
                full_title = name or brand_str
            brand, model, version = _split_brand_model_version(full_title)
            if not brand or not model:
                continue

            offers = node.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            price_cents = 0
            offer_url = str(node.get("url") or "").strip()
            if isinstance(offers, dict):
                raw_price = offers.get("price")
                if raw_price is not None:
                    try:
                        price_cents = max(0, int(round(float(str(raw_price).replace(",", ".")) * 100)))
                    except Exception:
                        price_cents = _parse_price_cents(str(raw_price))
                offer_url = str(offers.get("url") or offer_url).strip()
            resolved_url = urljoin(page_url, offer_url) if offer_url else None

            raw_year = node.get("vehicleModelDate") or node.get("productionDate") or node.get("modelDate")
            mfg_yr, mod_yr = _parse_years(str(raw_year or full_title))

            km = 0
            mileage_obj = node.get("mileageFromOdometer")
            if isinstance(mileage_obj, dict):
                raw_km = mileage_obj.get("value")
                if raw_km is not None:
                    try:
                        km = max(0, int(float(str(raw_km).replace(".", "").replace(",", "."))))
                    except Exception:
                        km = 0
            elif mileage_obj is not None:
                km = _parse_km(str(mileage_obj))

            raw_imgs = node.get("image")
            img_candidates: list[str] = []
            if isinstance(raw_imgs, str):
                img_candidates.append(raw_imgs)
            elif isinstance(raw_imgs, list):
                for entry in raw_imgs:
                    if isinstance(entry, str):
                        img_candidates.append(entry)
                    elif isinstance(entry, dict) and entry.get("url"):
                        img_candidates.append(str(entry["url"]))
            photos = [
                resolved
                for raw_img in img_candidates
                for resolved in [urljoin(page_url, raw_img.strip())]
                if _is_valid_photo_url(resolved)
            ][:12]

            ext_id = str(node.get("sku") or node.get("vehicleIdentificationNumber") or "").strip()
            if not ext_id:
                ext_id = _extract_id_from_url(resolved_url or "", full_title)
            if ext_id in seen_ids:
                continue
            seen_ids.add(ext_id)

            items.append(
                ExtractedVehicleItem(
                    external_id=ext_id[:160],
                    brand=brand,
                    model=model,
                    version=version,
                    manufacture_year=mfg_yr,
                    model_year=mod_yr,
                    asking_price_cents=price_cents,
                    mileage_km=km,
                    color=str(node.get("color") or "").strip()[:60] or None,
                    fuel=str(node.get("fuelType") or "").strip()[:60] or None,
                    transmission=str(node.get("vehicleTransmission") or "").strip()[:60] or None,
                    external_url=resolved_url,
                    photo_urls=photos,
                )
            )
    return items


class _AnchorCardParser(HTMLParser):
    """Captura blocos `<a>` que representam cards de anúncio em vitrines automotivas."""

    def __init__(self, page_url: str) -> None:
        super().__init__()
        self.page_url = page_url
        self.cards: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        if tag == "a" and self._current is None:
            href = attr_map.get("href", "")
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                self._current = {
                    "href": urljoin(self.page_url, href),
                    "texts": [],
                    "images": [],
                    "title": attr_map.get("title", ""),
                }
                self._depth = 1
                return
        elif self._current is not None:
            if tag == "a":
                self._depth += 1
            elif tag == "img":
                for key in ("data-src", "data-lazy", "data-lazy-src", "data-original", "src"):
                    val = attr_map.get(key, "")
                    if val:
                        resolved = urljoin(self.page_url, val)
                        if _is_valid_photo_url(resolved) and resolved not in self._current["images"]:
                            self._current["images"].append(resolved)
                alt = attr_map.get("alt", "")
                if alt:
                    self._current["texts"].append(alt)

    def handle_endtag(self, tag: str) -> None:
        if self._current is not None and tag == "a":
            self._depth -= 1
            if self._depth <= 0:
                self.cards.append(self._current)
                self._current = None
                self._depth = 0

    def handle_data(self, data: str) -> None:
        if self._current is not None and data:
            txt = re.sub(r"\s+", " ", unescape(data)).strip()
            if txt:
                self._current["texts"].append(txt)


def _looks_like_vehicle_card(href: str, combined_text: str, platform_hint: str) -> bool:
    lower_href = href.lower()
    lower_txt = combined_text.lower()
    has_price = bool(_PRICE_RE.search(combined_text))
    has_year = bool(_YEAR_SINGLE_RE.search(combined_text))
    if any(skip in lower_href for skip in ("wa.me/", "instagram.com", "facebook.com", "/contato", "/sobre", "/financiamento")):
        return False
    if platform_hint == "autocerto" and ("/veiculo/" in lower_href or "/detalhes" in lower_href):
        return True
    if platform_hint == "autoconf" and ("/veiculo/" in lower_href or "/estoque/" in lower_href):
        return has_price or has_year
    if platform_hint == "multipla" and ("/veiculo" in lower_href or "/multipla/" in lower_href or "/carro/" in lower_href):
        return has_price or has_year
    if has_price and has_year and any(b in combined_text.upper() for b in _SORTED_BRANDS):
        return True
    return "/veiculo" in lower_href and (has_price or has_year or "km" in lower_txt)


def _infer_vehicle_type(brand: str, model: str, href: str) -> str:
    lower_href = (href or "").lower()
    if "/motos/" in lower_href or "moto" in (brand or "").lower():
        return "motos"
    if "/caminhoes/" in lower_href:
        return "caminhoes"
    b_up = (brand or "").upper()
    m_up = (model or "").upper()
    if b_up in ("YAMAHA", "DAF", "KAWASAKI", "HARLEY-DAVIDSON", "TRIUMPH", "ROYAL ENFIELD"):
        if b_up == "YAMAHA" or "MOTO" in b_up:
            return "motos"
    if re.search(r"\b(?:LANDER|FAZER|TITAN|BROS|XRE|PCX|NMAX|CG\s*\d+|BIZ\s*\d+|CB\s*\d+|\d{3,4}CC)\b", m_up):
        return "motos"
    return "carros"


class _AutocertoResultParser(HTMLParser):
    """Parser linear O(n) para blocos <div class='...result-item...'> da plataforma AutoCerto."""

    def __init__(self) -> None:
        super().__init__()
        self.items: list[dict[str, Any]] = []
        self._cur: dict[str, Any] | None = None
        self._div_depth = 0
        self._in_brand = False
        self._in_model = False
        self._in_sub = False
        self._price_div_depth = 0
        self._image_div_depth = 0
        self._spec_span_depth = 0
        self._spec_in_small = False
        self._spec_in_strong = False
        self._spec_label_parts: list[str] = []
        self._spec_val_parts: list[str] = []

    def _finish_current(self) -> None:
        if self._cur is not None:
            if self._spec_span_depth > 0:
                self._flush_spec()
            self.items.append(self._cur)
        self._cur = None
        self._div_depth = 0
        self._in_brand = False
        self._in_model = False
        self._in_sub = False
        self._price_div_depth = 0
        self._image_div_depth = 0
        self._spec_span_depth = 0
        self._spec_in_small = False
        self._spec_in_strong = False
        self._spec_label_parts = []
        self._spec_val_parts = []

    def _flush_spec(self) -> None:
        if self._cur is not None:
            lbl = " ".join("".join(self._spec_label_parts).split()).strip()
            val = " ".join("".join(self._spec_val_parts).split()).strip()
            if lbl or val:
                self._cur["specs"].append((lbl, val))
        self._spec_label_parts = []
        self._spec_val_parts = []
        self._spec_in_small = False
        self._spec_in_strong = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        cls_low = attr_map.get("class", "").lower()
        cls_tokens = set(cls_low.split())

        if t == "div" and "result-item" in cls_tokens:
            if self._cur is not None:
                self._finish_current()
            self._cur = {
                "href": "",
                "brand_parts": [],
                "model_parts": [],
                "sub_parts": [],
                "img_alt": "",
                "price_parts": [],
                "specs": [],
                "all_text_parts": [],
                "has_image_div": False,
                "image_div_imgs": [],
                "all_imgs": [],
            }
            self._div_depth = 1
            return

        if self._cur is None:
            return

        if t == "div":
            self._div_depth += 1
            if self._price_div_depth > 0:
                self._price_div_depth += 1
            elif "price" in cls_tokens:
                self._price_div_depth = 1
            if self._image_div_depth > 0:
                self._image_div_depth += 1
            elif "result-item-image" in cls_low:
                self._cur["has_image_div"] = True
                self._image_div_depth = 1
        elif t == "a":
            href = attr_map.get("href", "")
            if not self._cur["href"] and "/veiculo/" in href.lower():
                self._cur["href"] = href
        elif t == "small":
            if "vehicle-brand-name" in cls_low:
                self._in_brand = True
            elif self._spec_span_depth > 0:
                self._spec_in_small = True
        elif t == "strong":
            if "vehicle-brand-model" in cls_low:
                self._in_model = True
            elif self._spec_span_depth > 0:
                self._spec_in_strong = True
        elif t == "h4":
            if "result-item-sub-title" in cls_low:
                self._in_sub = True
        elif t == "span":
            if self._spec_span_depth > 0:
                self._spec_span_depth += 1
            elif "vc-spec" in cls_tokens:
                self._spec_span_depth = 1
                self._spec_label_parts = []
                self._spec_val_parts = []
        elif t == "img":
            alt = attr_map.get("alt", "")
            if alt and not self._cur["img_alt"]:
                self._cur["img_alt"] = alt
            for key in ("data-src", "data-lazy", "data-original", "src"):
                src = attr_map.get(key, "")
                if src:
                    self._cur["all_imgs"].append(src)
                    if self._image_div_depth > 0:
                        self._cur["image_div_imgs"].append(src)
                    break

    def handle_data(self, data: str) -> None:
        if self._cur is None or not data:
            return
        self._cur["all_text_parts"].append(data)
        if self._in_brand:
            self._cur["brand_parts"].append(data)
        if self._in_model:
            self._cur["model_parts"].append(data)
        if self._in_sub:
            self._cur["sub_parts"].append(data)
        if self._price_div_depth > 0:
            self._cur["price_parts"].append(data)
        if self._spec_in_small:
            self._spec_label_parts.append(data)
        if self._spec_in_strong:
            self._spec_val_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._cur is None:
            return
        t = tag.lower()
        if t == "small":
            self._in_brand = False
            self._spec_in_small = False
        elif t == "strong":
            self._in_model = False
            self._spec_in_strong = False
        elif t == "h4":
            self._in_sub = False
        elif t == "span" and self._spec_span_depth > 0:
            self._spec_span_depth -= 1
            if self._spec_span_depth == 0:
                self._flush_spec()
        elif t == "div":
            if self._price_div_depth > 0:
                self._price_div_depth -= 1
            if self._image_div_depth > 0:
                self._image_div_depth -= 1
            self._div_depth -= 1
            if self._div_depth <= 0:
                self._finish_current()

    def close(self) -> None:
        super().close()
        if self._cur is not None:
            self._finish_current()


def _extract_autocerto_result_items(html: str, page_url: str) -> list[ExtractedVehicleItem]:
    parser = _AutocertoResultParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        return []
    if not parser.items:
        return []

    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()

    for block in parser.items:
        raw_href = str(block.get("href") or "").strip()
        if not raw_href:
            continue
        external_url = urljoin(page_url, unescape(raw_href))

        brand = " ".join("".join(block["brand_parts"]).split()).strip()
        model = " ".join("".join(block["model_parts"]).split()).strip()
        version: str | None = " ".join("".join(block["sub_parts"]).split()).strip() or None

        if not brand or not model:
            alt_text = str(block.get("img_alt") or "").strip()
            fallback_title = unescape(alt_text) if alt_text else f"{brand} {model}".strip()
            fb_brand, fb_model, fb_ver = _split_brand_model_version(fallback_title)
            brand = brand or fb_brand
            model = model or fb_model
            version = version or fb_ver

        if not brand or not model:
            continue

        ext_id = _extract_id_from_url(external_url, f"{brand}-{model}")
        if ext_id in seen_ids:
            continue
        seen_ids.add(ext_id)

        price_text = " ".join("".join(block["price_parts"]).split()).strip()
        asking_price_cents = _parse_price_cents(price_text) if price_text else 0

        fuel: str | None = None
        transmission: str | None = None
        color: str | None = None
        mileage_km = 0
        mfg_yr: int | None = None
        mod_yr: int | None = None

        for raw_label, val in block["specs"]:
            label = str(raw_label).lower()
            val_str = str(val).strip()
            if not val_str:
                continue
            if "combust" in label:
                fuel = val_str[:60]
            elif "câmbio" in label or "cambio" in label:
                transmission = val_str[:60]
            elif "km" in label:
                mileage_km = _parse_km(val_str)
            elif "ano" in label:
                mfg_yr, mod_yr = _parse_years(val_str)
            elif "cor" in label:
                color = val_str[:60]

        if mod_yr is None:
            mfg_yr, mod_yr = _parse_years(" ".join(block["all_text_parts"]))

        photos: list[str] = []
        raw_imgs = block["image_div_imgs"] if block["has_image_div"] else block["all_imgs"]
        for raw_src in raw_imgs:
            cand = urljoin(page_url, unescape(str(raw_src).strip()))
            if _is_valid_photo_url(cand) and cand not in photos:
                photos.append(cand)
                if len(photos) >= 12:
                    break

        items.append(
            ExtractedVehicleItem(
                external_id=ext_id,
                brand=brand[:80],
                model=model[:120],
                version=version[:160] if version else None,
                manufacture_year=mfg_yr,
                model_year=mod_yr,
                asking_price_cents=asking_price_cents,
                mileage_km=mileage_km,
                color=color,
                fuel=fuel,
                transmission=transmission,
                vehicle_type=_infer_vehicle_type(brand, model, external_url),
                external_url=external_url[:500],
                photo_urls=photos,
            )
        )

    return items


class _MultiplaDataCardParser(HTMLParser):
    """Extrai cards da plataforma Múltipla que expõem atributos data-id/data-link/data-imglink."""

    def __init__(self, page_url: str) -> None:
        super().__init__()
        self.page_url = page_url
        self.cards: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = tag
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        ext_id = attr_map.get("data-id", "")
        link = attr_map.get("data-link", "")
        desc = attr_map.get("data-description", "")
        if ext_id and (link or desc):
            self.cards.append(attr_map)


def _extract_multipla_data_cards(html: str, page_url: str) -> list[ExtractedVehicleItem]:
    parser = _MultiplaDataCardParser(page_url)
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        return []

    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    for card in parser.cards:
        ext_id = card.get("data-id", "").strip()[:160]
        if not ext_id or ext_id in seen_ids:
            continue
        raw_desc = unescape(card.get("data-description", "")).strip()
        raw_link = unescape(card.get("data-link", "")).strip()
        brand, model, version = _split_brand_model_version(raw_desc)
        if not brand or not model:
            continue
        seen_ids.add(ext_id)

        external_url = urljoin(page_url, raw_link) if raw_link else None
        raw_price = card.get("data-price", "").strip()
        price_cents = _parse_feed_price_cents(raw_price)
        mfg_yr, mod_yr = _parse_years(card.get("data-year", ""))
        raw_km = re.sub(r"\D", "", card.get("data-km", ""))
        km = int(raw_km) if raw_km.isdigit() else 0
        fuel = unescape(card.get("data-fuel", "")).strip()[:60] or None

        photo_candidates: list[str] = []
        raw_img = unescape(card.get("data-imglink", "")).strip()
        if raw_img:
            photo_candidates.append(urljoin(page_url, raw_img))
        for dom_photo in extract_carro57_photo_urls(html):
            if f"/{ext_id}_" in dom_photo:
                photo_candidates.append(urljoin(page_url, dom_photo))
        photos = _dedupe_carro57_urls(photo_candidates) if photo_candidates else []

        items.append(
            ExtractedVehicleItem(
                external_id=ext_id,
                brand=brand[:80],
                model=model[:120],
                version=version[:160] if version else None,
                manufacture_year=mfg_yr,
                model_year=mod_yr,
                asking_price_cents=price_cents,
                mileage_km=km,
                fuel=fuel,
                vehicle_type=_infer_vehicle_type(brand, model, external_url or ""),
                external_url=external_url[:500] if external_url else None,
                photo_urls=photos,
            )
        )
    return items


def _dedupe_carro57_urls(urls: list[str]) -> list[str]:
    """Deduplica variações de tamanho (_V_, _W_, _M_, _G_) da mesma foto no CDN carro57."""
    rank = {"W": 4, "G": 3, "M": 2, "V": 1}
    chosen: dict[str, tuple[int, str]] = {}
    order: list[str] = []
    for url in urls:
        if not _is_valid_photo_url(url):
            continue
        m = re.search(r"/(\d+_\d+)_([A-Z])_[^/]+$", url, re.IGNORECASE)
        if m:
            key = m.group(1)
            size_code = m.group(2).upper()
            score = rank.get(size_code, 0)
            if key not in chosen:
                chosen[key] = (score, url)
                order.append(key)
            elif score > chosen[key][0]:
                chosen[key] = (score, url)
        else:
            if url not in chosen:
                chosen[url] = (10, url)
                order.append(url)
    return [chosen[k][1] for k in order[:12]]


def extract_vehicles_from_html(
    html: str,
    page_url: str,
    platform_hint: str = "generic",
) -> list[ExtractedVehicleItem]:
    """Extrai catálogo de veículos via parser da plataforma, JSON-LD ou cards HTML."""
    if not html:
        return []

    if platform_hint == "autocerto" or ('result-item' in html and '/Veiculo/' in html):
        autocerto_items = _extract_autocerto_result_items(html, page_url)
        if autocerto_items:
            return autocerto_items

    if platform_hint == "multipla" or 'data-imglink=' in html:
        multipla_items = _extract_multipla_data_cards(html, page_url)
        if multipla_items:
            return multipla_items

    json_ld_items = _extract_from_json_ld(html, page_url)
    if json_ld_items:
        return json_ld_items

    parser = _AnchorCardParser(page_url)
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass

    items: list[ExtractedVehicleItem] = []
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()

    for card in parser.cards:
        href = str(card["href"])
        texts = [t for t in card["texts"] if t]
        combined = " ".join(texts)
        if not _looks_like_vehicle_card(href, combined, platform_hint):
            continue
        if href in seen_urls:
            continue

        raw_title = str(card.get("title") or "").strip()
        if not raw_title or not any(b in raw_title.upper() for b in _SORTED_BRANDS):
            for candidate_txt in texts:
                if _PRICE_RE.search(candidate_txt):
                    continue
                if any(b in candidate_txt.upper() for b in _SORTED_BRANDS):
                    raw_title = candidate_txt
                    break
        if not raw_title and texts:
            raw_title = texts[0]

        brand, model, version = _split_brand_model_version(raw_title)
        if not brand or not model:
            continue

        price_cents = _parse_price_cents(combined)
        mfg_yr, mod_yr = _parse_years(combined)
        km = _parse_km(combined)
        ext_id = _extract_id_from_url(href, f"{brand}-{model}-{mod_yr or ''}")
        if ext_id in seen_ids:
            continue
        seen_ids.add(ext_id)
        seen_urls.add(href)

        photos = [u for u in card["images"] if _is_valid_photo_url(u)][:12]
        if not photos and platform_hint == "autocerto":
            id_digits = re.findall(r"\d+", href)
            if id_digits:
                veh_num = id_digits[-1]
                for photo_url in extract_autocerto_photo_urls(html):
                    if f"/{veh_num}/" in photo_url and _is_valid_photo_url(photo_url):
                        photos.append(photo_url)
                        if len(photos) >= 12:
                            break

        items.append(
            ExtractedVehicleItem(
                external_id=ext_id,
                brand=brand,
                model=model,
                version=version,
                manufacture_year=mfg_yr,
                model_year=mod_yr,
                asking_price_cents=price_cents,
                mileage_km=km,
                external_url=href[:500],
                photo_urls=photos,
            )
        )

    return items


async def _fetch_html_with_redirects(
    url: str,
    client: httpx.AsyncClient,
) -> tuple[str, str]:
    current_url = validate_public_http_url(url)
    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    for _ in range(4):
        current_url = validate_public_http_url(current_url)
        try:
            resp = await client.get(current_url, headers=headers)
        except httpx.HTTPError as exc:
            raise FallbackToAgentRequired(f"Falha HTTP ao abrir vitrine ({exc.__class__.__name__}).") from exc

        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                raise FallbackToAgentRequired(f"Redirect HTTP {resp.status_code} sem cabeçalho Location.")
            current_url = urljoin(current_url, location)
            continue

        body = resp.text or ""
        waf_reason = detect_waf_block(resp.status_code, resp.headers, body)
        if waf_reason:
            raise WafBlockedError(waf_reason)
        if resp.status_code >= 400:
            raise FallbackToAgentRequired(f"HTTP {resp.status_code} ao acessar vitrine externa.")
        return body, current_url

    raise FallbackToAgentRequired("Muitos redirecionamentos ao acessar vitrine externa.")


def _clean_autoconf_brand(raw: str) -> str:
    txt = re.sub(r"^(?:GM|VW)\s*[-–]\s*", "", (raw or "").strip(), flags=re.IGNORECASE)
    return txt.strip()


def _parse_autoconf_price_cents(entry: Mapping[str, Any]) -> int:
    for key in ("valorpromocao", "valorvenda"):
        raw = entry.get(key)
        if raw is None or raw == "":
            continue
        try:
            val = float(str(raw).replace(",", "."))
            if val > 0:
                return int(round(val * 100))
        except Exception:
            continue
    return 0


async def _fetch_autoconf_stock_api(
    source_url: str,
    client: httpx.AsyncClient,
) -> list[ExtractedVehicleItem]:
    parsed = urlparse(source_url)
    if not parsed.scheme or not parsed.netloc:
        return []
    origin = f"{parsed.scheme}://{parsed.netloc}"
    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Referer": source_url,
    }
    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    total_pages = 1
    page = 1

    while page <= total_pages and page <= 50:
        api_url = validate_public_http_url(f"{origin}/api/stock?pagina={page}")
        try:
            resp = await client.get(api_url, headers=headers)
        except httpx.HTTPError:
            break
        waf_reason = detect_waf_block(resp.status_code, resp.headers, resp.text or "")
        if waf_reason:
            raise WafBlockedError(waf_reason)
        if resp.status_code != 200:
            break
        try:
            payload = resp.json()
        except Exception:
            break
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            break

        try:
            total_pages = max(1, min(50, int(payload.get("total_paginas") or 1)))
        except Exception:
            total_pages = 1

        rows = payload.get("data") or []
        if not rows:
            break

        for entry in rows:
            if not isinstance(entry, dict):
                continue
            ext_id = str(entry.get("id") or "").strip()[:160]
            if not ext_id or ext_id in seen_ids:
                continue

            raw_brand = str(
                entry.get("marca_semfipe")
                or entry.get("marca_apelido")
                or entry.get("marca_nome")
                or ""
            ).strip()
            brand = _clean_autoconf_brand(raw_brand)
            model_base = str(
                entry.get("modelopai_semfipe")
                or entry.get("modelopai_nome")
                or entry.get("modelo_nome")
                or ""
            ).strip()
            full_model = str(
                entry.get("modelo_semfipe") or entry.get("modelo_nome") or ""
            ).strip()
            if not brand or not model_base:
                continue
            seen_ids.add(ext_id)

            version: str | None = None
            if full_model and full_model.lower() != model_base.lower():
                if full_model.lower().startswith(model_base.lower()):
                    version = full_model[len(model_base) :].strip(" -|/") or None
                else:
                    version = full_model
            if not version:
                desc_ver = str(entry.get("versao_descricao") or "").strip()
                version = desc_ver or None

            def _safe_int(v: Any) -> int | None:
                try:
                    n = int(str(v).strip())
                    return n if 1900 <= n <= 2100 else None
                except Exception:
                    return None

            mfg_yr = _safe_int(entry.get("anofabricacao"))
            mod_yr = _safe_int(entry.get("anomodelo")) or mfg_yr
            if mfg_yr is None and mod_yr is not None:
                mfg_yr = mod_yr

            try:
                km = max(0, int(float(str(entry.get("km") or 0))))
            except Exception:
                km = 0

            tipo_slug = str(entry.get("tipo_slug") or "carros").strip().lower()
            vehicle_type = (
                tipo_slug if tipo_slug in ("carros", "motos", "caminhoes") else "carros"
            )
            marca_slug = str(entry.get("marca_slug") or "").strip()
            modelo_slug = str(entry.get("modelo_slug") or "").strip()
            external_url: str | None = None
            if tipo_slug and marca_slug and modelo_slug and mod_yr:
                external_url = (
                    f"{origin}/{tipo_slug}/{marca_slug}/{modelo_slug}/{mod_yr}/{ext_id}/"
                )

            photos: list[str] = []
            raw_fotos = entry.get("fotos")
            if isinstance(raw_fotos, list):
                for fobj in raw_fotos:
                    raw_u = (
                        str(fobj.get("url") or fobj.get("photo_url") or "").strip()
                        if isinstance(fobj, dict)
                        else str(fobj or "").strip()
                    )
                    if raw_u:
                        resolved = urljoin(origin, raw_u)
                        if _is_valid_photo_url(resolved) and resolved not in photos:
                            photos.append(resolved)
                            if len(photos) >= 12:
                                break
            if not photos and entry.get("foto"):
                cover_u = urljoin(origin, str(entry["foto"]).strip())
                if _is_valid_photo_url(cover_u):
                    photos.append(cover_u)

            items.append(
                ExtractedVehicleItem(
                    external_id=ext_id,
                    brand=brand[:80],
                    model=model_base[:120],
                    version=version[:160] if version else None,
                    manufacture_year=mfg_yr,
                    model_year=mod_yr,
                    asking_price_cents=_parse_autoconf_price_cents(entry),
                    mileage_km=km,
                    color=str(entry.get("cor_nome") or "").strip()[:60] or None,
                    fuel=str(entry.get("combustivel_nome") or "").strip()[:60] or None,
                    transmission=str(entry.get("cambio_nome") or "").strip()[:60] or None,
                    vehicle_type=vehicle_type,
                    external_url=external_url[:500] if external_url else None,
                    photo_urls=photos,
                )
            )
        page += 1

    return items


async def _enrich_missing_photos(
    vehicles: list[ExtractedVehicleItem],
    client: httpx.AsyncClient,
    *,
    existing_photo_counts: Mapping[str, int] | None = None,
) -> None:
    targets: list[ExtractedVehicleItem] = []
    for v in vehicles:
        if not v.external_url:
            continue
        if len(v.photo_urls) > 1:
            continue
        if existing_photo_counts is not None and existing_photo_counts.get(v.external_id, 0) >= 2:
            continue
        targets.append(v)
    targets = targets[:60]
    if not targets:
        return
    sem = asyncio.Semaphore(4)

    async def _fetch_detail(item: ExtractedVehicleItem) -> None:
        assert item.external_url is not None
        async with sem:
            try:
                detail_html, final_detail_url = await _fetch_html_with_redirects(item.external_url, client)
            except (WafBlockedError, FallbackToAgentRequired):
                return
            found = [
                u
                for u in extract_autocerto_photo_urls(detail_html)
                if _is_valid_photo_url(urljoin(final_detail_url, u))
            ]
            # Deduplica preservando ordem (até 12)
            dedup_found: list[str] = []
            for u in found:
                resolved = urljoin(final_detail_url, u)
                if resolved not in dedup_found:
                    dedup_found.append(resolved)
                    if len(dedup_found) >= 12:
                        break
            found = dedup_found

            if not found:
                carro57_raw = [
                    urljoin(final_detail_url, u)
                    for u in extract_carro57_photo_urls(detail_html)
                ]
                if carro57_raw:
                    found = _dedupe_carro57_urls(carro57_raw)

            if not found:
                for raw_src in _extract_img_srcs_from_html(detail_html):
                    cand = urljoin(final_detail_url, raw_src.strip())
                    if _is_valid_photo_url(cand) and cand not in found:
                        found.append(cand)
                        if len(found) >= 12:
                            break
            if found:
                item.photo_urls = found

    await asyncio.gather(*(_fetch_detail(v) for v in targets))


async def fetch_and_extract_catalog(
    source_url: str,
    platform_hint: str,
    *,
    client: httpx.AsyncClient | None = None,
    existing_photo_counts: Mapping[str, int] | None = None,
) -> ExtractedCatalogResult:
    """Busca a vitrine via HTTP e extrai metadados da loja e catálogo de veículos."""
    if client is None:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as own_client:
            return await fetch_and_extract_catalog(
                source_url,
                platform_hint,
                client=own_client,
                existing_photo_counts=existing_photo_counts,
            )

    html, final_url = await _fetch_html_with_redirects(source_url, client)
    store_meta = extract_store_metadata_from_html(html, final_url)

    if platform_hint == "autoconf":
        api_vehicles = await _fetch_autoconf_stock_api(final_url, client)
        if api_vehicles:
            return ExtractedCatalogResult(store=store_meta, vehicles=api_vehicles, final_url=final_url)

    vehicles = extract_vehicles_from_html(html, final_url, platform_hint)
    if not vehicles:
        raise FallbackToAgentRequired(
            "Nenhum veículo estruturado identificado pelo extrator HTTP."
        )
    await _enrich_missing_photos(vehicles, client, existing_photo_counts=existing_photo_counts)
    return ExtractedCatalogResult(store=store_meta, vehicles=vehicles, final_url=final_url)


# ---------------------------------------------------------------------------
# Extrator de Feed Oficial (XML / JSON automotivo padrão BR)
# ---------------------------------------------------------------------------

_MAX_FEED_BYTES = 20 * 1024 * 1024
_XML_UNSAFE_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_FEED_VEHICLE_NODE_TAGS = frozenset(
    {
        "veiculo",
        "vehicle",
        "carro",
        "anuncio",
        "ad",
        "item",
        "listing",
        "automovel",
        "moto",
        "caminhao",
        "oferta",
    }
)
_FEED_VEHICLE_SIGNAL_KEYS = frozenset(
    {
        "id",
        "codigo",
        "id_veiculo",
        "codigo_veiculo",
        "vehicle_id",
        "listing_id",
        "anuncio_id",
        "ad_id",
        "sku",
        "referencia",
        "marca",
        "make",
        "brand",
        "fabricante",
        "modelo",
        "model",
        "titulo",
        "title",
        "nome",
        "preco",
        "valor",
        "price",
        "valor_venda",
    }
)
_FEED_STORE_NODE_TAGS = frozenset({"loja", "revenda", "store", "dealer", "concessionaria"})
_FEED_PHOTO_CONTAINER_TAGS = frozenset({"fotos", "imagens", "images", "photos", "galeria", "gallery"})
_FEED_PHOTO_LEAF_KEYS = frozenset(
    {
        "foto",
        "fotos",
        "imagem",
        "imagens",
        "image",
        "images",
        "image_link",
        "additional_image_link",
        "photo",
        "photos",
        "photo_url",
        "image_url",
        "foto_capa",
        "imagem_principal",
        "thumbnail",
    }
)


def _norm_feed_key(raw: str) -> str:
    local = (raw or "").rsplit("}", 1)[-1].strip().lower()
    decomposed = unicodedata.normalize("NFKD", local)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[\s\-]+", "_", ascii_only).strip("_")


def _parse_feed_price_cents(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(round(float(raw) * 100))) if raw > 0 else 0

    cleaned = re.sub(r"(?i)\b(?:brl|r\$)\b", "", str(raw)).replace("R$", "").strip()
    cleaned = re.sub(r"[^\d.,]", "", cleaned)
    if not cleaned:
        return 0

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            normalized = cleaned.replace(".", "").replace(",", ".")
        else:
            normalized = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3:
            normalized = cleaned.replace(",", "")
        elif len(parts) > 2:
            normalized = cleaned.replace(",", "")
        else:
            normalized = cleaned.replace(",", ".")
    elif "." in cleaned:
        parts = cleaned.split(".")
        if len(parts) == 2 and len(parts[1]) == 3 and parts[0].isdigit():
            normalized = cleaned.replace(".", "")
        elif len(parts) > 2:
            normalized = cleaned.replace(".", "")
        else:
            normalized = cleaned
    else:
        normalized = cleaned

    try:
        val = float(normalized)
        return max(0, int(round(val * 100))) if val > 0 else 0
    except ValueError:
        return 0


def _parse_feed_int(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return max(0, int(round(float(raw))))
    digits = re.sub(r"\D", "", str(raw))
    return int(digits) if digits else 0


def _parse_feed_year(raw: Any) -> int | None:
    yr = _parse_feed_int(raw)
    if 1900 <= yr <= 2039:
        return yr
    return None


def _normalize_feed_vehicle_type(raw: Any, fallback_url: str = "") -> str:
    txt = _norm_feed_key(str(raw or ""))
    if any(tok in txt for tok in ("moto", "motorcycle", "scooter", "quadriciclo")):
        return "motos"
    if any(tok in txt for tok in ("caminh", "truck", "pesado", "carreta", "onibus")):
        return "caminhoes"
    if "/motos/" in fallback_url.lower():
        return "motos"
    if "/caminhoes/" in fallback_url.lower():
        return "caminhoes"
    return "carros"


def _split_photo_text_candidates(raw: str) -> list[str]:
    txt = unescape((raw or "").strip())
    if not txt:
        return []
    if any(sep in txt for sep in (",", ";", "|", "\n")):
        return [part.strip() for part in re.split(r"[,;|\r\n]+", txt) if part.strip()]
    return [txt]


def _extract_feed_photo_urls(raw_urls: Iterable[str], base_url: str) -> list[str]:
    resolved_all: list[str] = []
    for raw in raw_urls:
        for candidate in _split_photo_text_candidates(raw):
            resolved = urljoin(base_url, candidate)
            if _is_valid_photo_url(resolved) and resolved not in resolved_all:
                resolved_all.append(resolved)

    if any("carro57.com.br/" in u.lower() for u in resolved_all):
        carro57_urls = [u for u in resolved_all if "carro57.com.br/" in u.lower()]
        other_urls = [u for u in resolved_all if "carro57.com.br/" not in u.lower()]
        deduped = _dedupe_carro57_urls(carro57_urls)
        for u in other_urls:
            if u not in deduped:
                deduped.append(u)
        return deduped[:12]

    return resolved_all[:12]


def _first_feed_value(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        val = mapping.get(key)
        if val is not None and str(val).strip() != "":
            return val
    return None


def _build_vehicle_from_feed_fields(
    fields: Mapping[str, Any],
    photo_candidates: Iterable[str],
    base_url: str,
) -> ExtractedVehicleItem | None:
    raw_brand = _first_feed_value(fields, ("marca", "make", "brand", "fabricante", "brand_name"))
    raw_model = _first_feed_value(fields, ("modelo", "model", "model_name"))
    raw_version = _first_feed_value(fields, ("versao", "version", "trim", "modelo_versao", "submodelo"))
    raw_title = _first_feed_value(fields, ("titulo", "title", "nome", "name", "veiculo", "descricao_curta"))

    brand = _clean_autoconf_brand(str(raw_brand)) if raw_brand else ""
    model = str(raw_model).strip() if raw_model else ""
    version = str(raw_version).strip() if raw_version else None

    if brand and model:
        if not version and " " in model:
            model_parts = model.split(" ", 1)
            model = model_parts[0].strip()
            version = model_parts[1].strip() or None
    else:
        combined_title = " ".join(part for part in (brand, model, str(raw_title or "").strip()) if part).strip()
        if not combined_title:
            return None
        parsed_brand, parsed_model, parsed_version = _split_brand_model_version(combined_title)
        brand = brand or parsed_brand
        model = model or parsed_model
        version = version or parsed_version

    if not brand or not model:
        return None

    mfg_yr = _parse_feed_year(
        _first_feed_value(fields, ("ano_fabricacao", "anofabricacao", "ano_fab", "manufacture_year", "year_fab"))
    )
    mod_yr = _parse_feed_year(
        _first_feed_value(fields, ("ano_modelo", "anomodelo", "ano_mod", "model_year", "ano", "year"))
    )
    if mfg_yr is None and mod_yr is not None:
        mfg_yr = mod_yr
    if mod_yr is None and mfg_yr is not None:
        mod_yr = mfg_yr
    if mfg_yr is None and mod_yr is None and raw_title:
        mfg_yr, mod_yr = _parse_years(str(raw_title))

    raw_price = _first_feed_value(
        fields,
        (
            "preco_promocional",
            "valor_promocao",
            "valorpromocao",
            "sale_price",
            "preco",
            "valor",
            "valor_venda",
            "valorvenda",
            "price",
            "asking_price",
        ),
    )
    asking_price_cents = _parse_feed_price_cents(raw_price)

    mileage_km = _parse_feed_int(
        _first_feed_value(fields, ("km", "quilometragem", "kilometragem", "mileage", "odometro", "odometer"))
    )
    color = str(_first_feed_value(fields, ("cor", "color", "cor_nome")) or "").strip()[:60] or None
    fuel = str(_first_feed_value(fields, ("combustivel", "fuel", "fuel_type", "combustivel_nome")) or "").strip()[:60] or None
    transmission = str(
        _first_feed_value(fields, ("cambio", "transmissao", "transmission", "cambio_nome")) or ""
    ).strip()[:60] or None
    description = str(
        _first_feed_value(fields, ("descricao", "description", "observacao", "observacoes", "obs")) or ""
    ).strip()[:4000] or None

    raw_url = _first_feed_value(
        fields,
        ("url", "link", "url_anuncio", "link_anuncio", "external_url", "permalink"),
    )
    external_url = urljoin(base_url, str(raw_url).strip())[:500] if raw_url else None

    raw_id = _first_feed_value(
        fields,
        (
            "id",
            "codigo",
            "id_veiculo",
            "codigo_veiculo",
            "vehicle_id",
            "listing_id",
            "anuncio_id",
            "ad_id",
            "sku",
            "referencia",
            "cod",
            "id_anuncio",
            "external_id",
        ),
    )
    ext_id = str(raw_id).strip()[:160] if raw_id is not None and str(raw_id).strip() else ""
    if not ext_id:
        ext_id = _extract_id_from_url(external_url or "", f"{brand}-{model}-{mod_yr or ''}")

    vehicle_type = _normalize_feed_vehicle_type(
        _first_feed_value(fields, ("tipo", "type", "categoria", "category", "vehicle_type")),
        external_url or "",
    )
    photos = _extract_feed_photo_urls(photo_candidates, base_url)

    return ExtractedVehicleItem(
        external_id=ext_id,
        brand=brand[:80],
        model=model[:120],
        version=version[:160] if version else None,
        manufacture_year=mfg_yr,
        model_year=mod_yr,
        asking_price_cents=asking_price_cents,
        mileage_km=mileage_km,
        color=color,
        fuel=fuel,
        transmission=transmission,
        vehicle_type=vehicle_type,
        external_url=external_url,
        description=description,
        photo_urls=photos,
    )


def _collect_xml_vehicle_nodes(elem: ET.Element, out: list[ET.Element]) -> None:
    tag = _norm_feed_key(elem.tag)
    if tag in _FEED_VEHICLE_NODE_TAGS:
        child_keys = {_norm_feed_key(c.tag) for c in elem}
        attr_keys = {_norm_feed_key(k) for k in elem.attrib}
        if (child_keys | attr_keys) & _FEED_VEHICLE_SIGNAL_KEYS:
            out.append(elem)
            return
    for child in elem:
        _collect_xml_vehicle_nodes(child, out)


def _collect_xml_photos(elem: ET.Element) -> list[str]:
    urls: list[str] = []

    def _walk_photo_branch(node: ET.Element) -> None:
        if node.text and node.text.strip():
            urls.append(node.text.strip())
        for attr_name in ("url", "src", "href", "link"):
            attr_val = node.attrib.get(attr_name)
            if attr_val and attr_val.strip():
                urls.append(attr_val.strip())
        for sub in node:
            _walk_photo_branch(sub)

    for child in elem:
        key = _norm_feed_key(child.tag)
        if key in _FEED_PHOTO_CONTAINER_TAGS or key in _FEED_PHOTO_LEAF_KEYS or key.startswith(("foto", "imagem", "image")):
            _walk_photo_branch(child)

    for attr_k, attr_v in elem.attrib.items():
        if _norm_feed_key(attr_k) in _FEED_PHOTO_LEAF_KEYS and attr_v.strip():
            urls.append(attr_v.strip())
    return urls


def _extract_store_meta_from_mapping(fields: Mapping[str, Any]) -> ExtractedStoreMetadata:
    return ExtractedStoreMetadata(
        name=str(_first_feed_value(fields, ("nome", "name", "razao_social", "loja")) or "").strip()[:160] or None,
        whatsapp=str(_first_feed_value(fields, ("whatsapp", "celular", "fone_whatsapp")) or "").strip()[:40] or None,
        phone=str(_first_feed_value(fields, ("telefone", "phone", "fone")) or "").strip()[:40] or None,
        email=str(_first_feed_value(fields, ("email", "e_mail")) or "").strip()[:255] or None,
        city=str(_first_feed_value(fields, ("cidade", "city")) or "").strip()[:120] or None,
        state=str(_first_feed_value(fields, ("estado", "uf", "state")) or "").strip().upper()[:10] or None,
        address=str(_first_feed_value(fields, ("endereco", "address", "logradouro")) or "").strip()[:255] or None,
        instagram_url=str(_first_feed_value(fields, ("instagram", "instagram_url")) or "").strip()[:255] or None,
    )


def parse_vehicles_from_xml_feed(
    xml_text: str,
    base_url: str,
) -> tuple[ExtractedStoreMetadata, list[ExtractedVehicleItem]]:
    """Extrai catálogo e metadados opcionais da loja a partir de feed XML automotivo."""
    clean_xml = (xml_text or "").lstrip("\ufeff \t\r\n")
    if len(clean_xml) > 15_000_000:
        raise FeedExtractionError("Feed XML excede o tamanho máximo permitido (15 MB).")
    if _XML_UNSAFE_RE.search(clean_xml):
        raise FeedExtractionError("XML rejeitado pela política de segurança (DOCTYPE/ENTITY não permitido).")
    try:
        root = ET.fromstring(clean_xml)
    except ET.ParseError as exc:
        raise FeedExtractionError(f"XML inválido no feed oficial: {exc}") from exc

    store_meta = ExtractedStoreMetadata()
    for node in root.iter():
        if _norm_feed_key(node.tag) in _FEED_STORE_NODE_TAGS:
            store_fields = {_norm_feed_key(k): v for k, v in node.attrib.items() if v and v.strip()}
            for sub in node:
                if sub.text and sub.text.strip():
                    store_fields.setdefault(_norm_feed_key(sub.tag), sub.text.strip())
            store_meta = _extract_store_meta_from_mapping(store_fields)
            break

    vehicle_nodes: list[ET.Element] = []
    _collect_xml_vehicle_nodes(root, vehicle_nodes)

    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    for vnode in vehicle_nodes:
        fields: dict[str, Any] = {
            _norm_feed_key(k): v.strip()
            for k, v in vnode.attrib.items()
            if v and v.strip()
        }
        for child in vnode:
            ckey = _norm_feed_key(child.tag)
            if ckey in _FEED_PHOTO_CONTAINER_TAGS or ckey in _FEED_PHOTO_LEAF_KEYS:
                continue
            if len(child) == 0 and child.text and child.text.strip():
                fields.setdefault(ckey, unescape(child.text.strip()))
            elif len(child) > 0:
                # Suporte a sub-blocos simples como <preco><valor>...</valor></preco> ou <mileage><value>...</value></mileage>
                nested_val = _first_feed_value(
                    {_norm_feed_key(sc.tag): (sc.text or "").strip() for sc in child if sc.text},
                    ("valor", "value", "nome", "name", "url"),
                )
                if nested_val:
                    fields.setdefault(ckey, unescape(str(nested_val)))
        photos = _collect_xml_photos(vnode)
        item = _build_vehicle_from_feed_fields(fields, photos, base_url)
        if item is None or item.external_id in seen_ids:
            continue
        seen_ids.add(item.external_id)
        items.append(item)

    return store_meta, items


def _collect_json_photos(entry: Mapping[str, Any]) -> list[str]:
    urls: list[str] = []
    norm_map = {_norm_feed_key(str(k)): v for k, v in entry.items()}

    def _consume(val: Any) -> None:
        if isinstance(val, str) and val.strip():
            urls.append(val.strip())
        elif isinstance(val, Mapping):
            u = _first_feed_value(
                {_norm_feed_key(str(k)): v for k, v in val.items()},
                ("url", "src", "href", "link", "imagem", "foto", "photo_url", "image_url", "arquivo", "path"),
            )
            if u:
                urls.append(str(u).strip())
        elif isinstance(val, list):
            for elem in val:
                _consume(elem)

    for key in (
        "fotos",
        "photos",
        "imagens",
        "images",
        "galeria",
        "gallery",
        "foto_capa",
        "imagem_principal",
        "image_link",
        "additional_image_link",
        "foto",
        "imagem",
        "image",
    ):
        if key in norm_map:
            _consume(norm_map[key])
    return urls


def _extract_json_vehicle_records(payload: Any) -> tuple[ExtractedStoreMetadata, list[Mapping[str, Any]]]:
    store_meta = ExtractedStoreMetadata()
    if isinstance(payload, list):
        return store_meta, [item for item in payload if isinstance(item, Mapping)]

    if not isinstance(payload, Mapping):
        return store_meta, []

    norm_root = {_norm_feed_key(str(k)): v for k, v in payload.items()}
    for store_key in ("loja", "revenda", "store", "dealer", "concessionaria"):
        sub = norm_root.get(store_key)
        if isinstance(sub, Mapping):
            store_meta = _extract_store_meta_from_mapping(
                {_norm_feed_key(str(k)): v for k, v in sub.items()}
            )
            break

    container_keys = (
        "veiculos",
        "vehicles",
        "estoque",
        "items",
        "data",
        "ads",
        "anuncios",
        "listings",
        "results",
        "carros",
        "rows",
    )
    queue: list[Any] = [norm_root]
    visited = 0
    while queue and visited < 10:
        cur = queue.pop(0)
        visited += 1
        if not isinstance(cur, Mapping):
            continue
        cur_norm = {_norm_feed_key(str(k)): v for k, v in cur.items()}
        for key in container_keys:
            val = cur_norm.get(key)
            if isinstance(val, list):
                return store_meta, [elem for elem in val if isinstance(elem, Mapping)]
            if isinstance(val, Mapping):
                queue.append(val)
    return store_meta, []


def parse_vehicles_from_json_feed(
    json_text: str,
    base_url: str,
) -> tuple[ExtractedStoreMetadata, list[ExtractedVehicleItem]]:
    """Extrai catálogo e metadados opcionais da loja a partir de feed JSON automotivo."""
    clean_json = (json_text or "").lstrip("\ufeff \t\r\n")
    try:
        payload = json.loads(clean_json)
    except json.JSONDecodeError as exc:
        raise FeedExtractionError(f"JSON inválido no feed oficial: {exc}") from exc

    store_meta, records = _extract_json_vehicle_records(payload)
    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    for rec in records:
        fields = {_norm_feed_key(str(k)): v for k, v in rec.items() if not isinstance(v, (list, dict))}
        photos = _collect_json_photos(rec)
        item = _build_vehicle_from_feed_fields(fields, photos, base_url)
        if item is None or item.external_id in seen_ids:
            continue
        seen_ids.add(item.external_id)
        items.append(item)

    return store_meta, items


def parse_feed_content(
    content: str,
    feed_url: str,
    *,
    content_type: str | None = None,
) -> tuple[ExtractedCatalogResult, str]:
    """Identifica formato XML/JSON, valida segurança e retorna ExtractedCatalogResult."""
    body = (content or "").lstrip("\ufeff \t\r\n")
    if not body:
        raise FeedExtractionError("O feed retornou conteúdo vazio.")

    ct_lower = (content_type or "").lower()
    snippet_lower = body[:512].lower()
    if "<html" in snippet_lower or "<!doctype html" in snippet_lower or "text/html" in ct_lower:
        raise FeedExtractionError("A URL retornou uma página HTML em vez de um feed XML ou JSON.")

    if body.startswith(("{", "[")) or "application/json" in ct_lower:
        detected_format = "json_feed"
        store_meta, vehicles = parse_vehicles_from_json_feed(body, feed_url)
    elif body.startswith("<") or "xml" in ct_lower:
        detected_format = "xml_feed"
        store_meta, vehicles = parse_vehicles_from_xml_feed(body, feed_url)
    else:
        raise FeedExtractionError("Formato de feed não reconhecido (esperado XML ou JSON válido).")

    if not vehicles:
        raise FeedExtractionError("Feed lido com sucesso, mas nenhum veículo válido foi identificado.")

    return ExtractedCatalogResult(store=store_meta, vehicles=vehicles, final_url=feed_url), detected_format


async def _fetch_feed_payload_with_redirects(
    feed_url: str,
    client: httpx.AsyncClient,
) -> tuple[str, str, str]:
    try:
        current_url = validate_public_http_url(feed_url, max_len=1000)
    except FallbackToAgentRequired as exc:
        raise FeedExtractionError(str(exc)) from exc

    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "application/xml, text/xml, application/json, text/plain, */*",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    for _ in range(4):
        try:
            current_url = validate_public_http_url(current_url, max_len=1000)
            resp = await client.get(current_url, headers=headers)
        except FallbackToAgentRequired as exc:
            raise FeedExtractionError(str(exc)) from exc
        except httpx.HTTPError as exc:
            raise FeedExtractionError(
                f"Falha HTTP ao acessar feed oficial ({exc.__class__.__name__})."
            ) from exc

        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                raise FeedExtractionError(f"Redirect HTTP {resp.status_code} sem cabeçalho Location no feed.")
            current_url = urljoin(current_url, location)
            continue

        raw_bytes = resp.content or b""
        if len(raw_bytes) > _MAX_FEED_BYTES:
            raise FeedExtractionError("O arquivo de feed excede o limite máximo de 20 MB.")

        body = resp.text or ""
        waf_reason = detect_waf_block(resp.status_code, resp.headers, body)
        if waf_reason:
            raise WafBlockedError(waf_reason)
        if resp.status_code >= 400:
            raise FeedExtractionError(f"HTTP {resp.status_code} ao acessar feed oficial.")
        return body, current_url, resp.headers.get("content-type", "")

    raise FeedExtractionError("Muitos redirecionamentos ao acessar feed oficial.")


async def fetch_and_extract_feed(
    feed_url: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> tuple[ExtractedCatalogResult, str]:
    """Baixa e interpreta feed oficial XML/JSON sem interagir com o HTML da loja."""
    if client is None:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=False) as own_client:
            return await fetch_and_extract_feed(feed_url, client=own_client)

    body, final_url, content_type = await _fetch_feed_payload_with_redirects(feed_url, client)
    return parse_feed_content(body, final_url, content_type=content_type)


def extract_assisted_content(
    raw_content: str,
    source_url: str,
    platform_hint: str = "generic",
) -> tuple[ExtractedCatalogResult, str] | None:
    """Extrai catálogo completo de conteúdo colado do navegador (HTML F12, JSON ou XML) sem corte de 120 KB."""
    body = (raw_content or "").lstrip("\ufeff \t\r\n")
    if not body:
        return None

    if platform_hint == "olx" or "olx.com.br" in (source_url or "").lower():
        catalog, stats = extract_olx_catalog_from_contents([body], source_url)
        if stats.raw_ads_found == 0:
            return None
        return catalog, "assisted_olx"

    snippet = body[:512].lower()
    is_html = "<html" in snippet or "<!doctype html" in snippet
    if not is_html and (body.startswith(("{", "[")) or body.startswith("<")):
        try:
            catalog, fmt = parse_feed_content(body, source_url)
            return catalog, f"assisted_{fmt}"
        except FeedExtractionError:
            pass

    store_meta = extract_store_metadata_from_html(body, source_url)
    vehicles = extract_vehicles_from_html(body, source_url, platform_hint)
    if not vehicles:
        return None
    return (
        ExtractedCatalogResult(store=store_meta, vehicles=vehicles, final_url=source_url),
        "assisted_html",
    )


# ---------------------------------------------------------------------------
# Extrator Determinístico OLX Brasil (Regional / Particulares)
# ---------------------------------------------------------------------------

_OLX_MA_REGIONS: dict[str, str] = {
    "imperatriz": "regiao-de-imperatriz/imperatriz",
    "acailandia": "regiao-de-imperatriz/acailandia",
    "balsas": "regiao-de-imperatriz/balsas",
    "joao-lisboa": "regiao-de-imperatriz/joao-lisboa",
    "sao-luis": "regiao-de-sao-luis/sao-luis",
    "sao-jose-de-ribamar": "regiao-de-sao-luis/sao-jose-de-ribamar",
    "paco-do-lumiar": "regiao-de-sao-luis/paco-do-lumiar",
    "caxias": "regiao-de-caxias/caxias",
    "timon": "regiao-de-caxias/timon",
    "codo": "regiao-de-caxias/codo",
}

_OLX_PROF_TYPES = frozenset({"professional", "dealer", "pro", "lojista", "store", "pj"})
_OLX_UF_LIST = frozenset(
    {
        "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG",
        "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
    }
)
_OLX_AD_ID_RE = re.compile(r"-(\d{7,12})(?:\?|$|/)")
_OLX_PLATE_RE = re.compile(r"\b([A-Z]{3}[-\s]?\d[A-Z0-9]\d{2})\b", re.IGNORECASE)


def _norm_geo_text(value: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", (value or "").strip())
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", ascii_only).strip().lower()
    return re.sub(r"\s+", " ", cleaned)


def _slugify_geo(value: str | None) -> str:
    return _norm_geo_text(value).replace(" ", "-")


def _parse_target_cities(city_spec: str | None) -> list[str]:
    if not city_spec:
        return []
    parts = [p.strip() for p in re.split(r"[,;/]+", city_spec) if p.strip()]
    normalized = [_norm_geo_text(p) for p in parts if _norm_geo_text(p)]
    if any(p in ("todo o estado", "estado", "todos", "todas", "ma") for p in normalized):
        return []
    return normalized


def build_olx_regional_url(
    state: str | None,
    cities: Iterable[str] | None = None,
    *,
    seller_filter: str = "private",
) -> str:
    """Monta a URL canônica da OLX Brasil para veículos por UF e cidade."""
    uf_slug = _slugify_geo(state or "ma") or "ma"
    clean_cities = [_slugify_geo(c) for c in (cities or []) if _slugify_geo(c)]
    base = f"https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-{uf_slug}"
    if len(clean_cities) == 1 and uf_slug == "ma":
        region_path = _OLX_MA_REGIONS.get(clean_cities[0])
        if region_path:
            base = f"{base}/{region_path}"
    if seller_filter == "private":
        return f"{base}?f=p"
    return base


def _extract_olx_next_data_from_html(html: str) -> dict[str, Any] | None:
    blocks = _extract_script_blocks(html or "", script_id="__NEXT_DATA__")
    if not blocks:
        return None
    raw_json = unescape(blocks[0].strip())
    if not raw_json:
        return None
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _looks_like_olx_ad_dict(item: Any) -> bool:
    if not isinstance(item, Mapping):
        return False
    raw_url = str(item.get("url") or item.get("permalink") or "").strip().lower()
    has_list_id = bool(item.get("listId") or item.get("adId"))
    has_olx_url = bool(
        raw_url and ("/autos-e-pecas/" in raw_url or _OLX_AD_ID_RE.search(raw_url))
    )
    has_title = bool(item.get("subject") or item.get("title"))
    if not has_title and item.get("name") and has_list_id:
        has_title = True
    if not has_title or not (has_list_id or has_olx_url):
        return False
    has_ad_signal = any(
        item.get(k) is not None
        for k in ("price", "priceValue", "properties", "images", "thumbnail", "locationDetails", "professionalAd")
    )
    return has_ad_signal


def _score_olx_ad_list(matched: list[dict[str, Any]]) -> int:
    sample = matched[:10]
    score = len(matched) * 10
    for ad in sample:
        if ad.get("listId") or ad.get("adId"):
            score += 20
        if ad.get("price") or ad.get("priceValue"):
            score += 10
        if ad.get("properties") or ad.get("images") or ad.get("locationDetails"):
            score += 10
    return score


def _find_olx_ads_in_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [dict(x) for x in payload if _looks_like_olx_ad_dict(x)]
    if not isinstance(payload, Mapping):
        return []

    props = payload.get("props")
    if isinstance(props, Mapping):
        page_props = props.get("pageProps")
        if isinstance(page_props, Mapping):
            direct_paths = (
                page_props.get("ads"),
                (page_props.get("initialState") or {}).get("adList", {}).get("ads")
                if isinstance(page_props.get("initialState"), Mapping)
                and isinstance((page_props.get("initialState") or {}).get("adList"), Mapping)
                else None,
                (page_props.get("listing") or {}).get("ads")
                if isinstance(page_props.get("listing"), Mapping)
                else None,
                (page_props.get("initialData") or {}).get("ads")
                if isinstance(page_props.get("initialData"), Mapping)
                else None,
            )
            for candidate in direct_paths:
                if isinstance(candidate, list):
                    matched = [dict(x) for x in candidate if _looks_like_olx_ad_dict(x)]
                    if matched:
                        return matched

    best_score = -1
    best_ads: list[dict[str, Any]] = []
    queue: list[Any] = [payload]
    visited = 0
    while queue and visited < 350:
        cur = queue.pop(0)
        visited += 1
        if isinstance(cur, list):
            matched = [dict(x) for x in cur if _looks_like_olx_ad_dict(x)]
            if matched:
                sc = _score_olx_ad_list(matched)
                if sc > best_score:
                    best_score = sc
                    best_ads = matched
            for elem in cur[:20]:
                if isinstance(elem, (dict, list)):
                    queue.append(elem)
        elif isinstance(cur, Mapping):
            for key in ("ads", "adList", "listing", "initialData", "items", "results", "data"):
                val = cur.get(key)
                if isinstance(val, list):
                    matched = [dict(x) for x in val if _looks_like_olx_ad_dict(x)]
                    if matched:
                        sc = _score_olx_ad_list(matched)
                        if sc > best_score:
                            best_score = sc
                            best_ads = matched
                if isinstance(val, (dict, list)):
                    queue.append(val)
            for val in cur.values():
                if isinstance(val, (dict, list)):
                    queue.append(val)
    return best_ads


_NEXT_F_PUSH_RE = re.compile(
    r'self\.__next_f\.push\(\[\s*\d+\s*,\s*("(?:[^"\\]|\\.)*")\s*\]\)',
    re.DOTALL,
)
_OLX_TIMESTAMP_RE = re.compile(
    r"^(?:hoje|ontem|\d{1,2}\s+de\s+[a-zç]{3,10})(?:[,\s]+\d{2}:\d{2})?$",
    re.IGNORECASE,
)


def _extract_olx_next_f_ads(html: str) -> list[dict[str, Any]]:
    """Extrai anúncios OLX de payloads Next.js App Router (`self.__next_f.push`)."""
    chunks: list[str] = []
    for match in _NEXT_F_PUSH_RE.finditer(html or ""):
        try:
            decoded = json.loads(match.group(1))
            if isinstance(decoded, str) and ("listId" in decoded or "autos-e-pecas" in decoded):
                chunks.append(decoded)
        except Exception:
            continue
    if not chunks:
        return []

    decoder = json.JSONDecoder()
    found_ads: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for chunk in chunks:
        for key_pattern in ('"ads":', '"adList":', '{"listId"'):
            start = 0
            while True:
                idx = chunk.find(key_pattern, start)
                if idx < 0:
                    break
                obj_idx = idx + len(key_pattern) if key_pattern.endswith(":") else idx
                while obj_idx < len(chunk) and chunk[obj_idx] in " \t\r\n":
                    obj_idx += 1
                try:
                    parsed, end_idx = decoder.raw_decode(chunk, obj_idx)
                except json.JSONDecodeError:
                    start = idx + len(key_pattern)
                    continue
                for candidate in _find_olx_ads_in_payload(
                    [parsed] if key_pattern == '{"listId"' else parsed
                ):
                    ad_id = str(
                        candidate.get("listId")
                        or candidate.get("adId")
                        or _extract_olx_ad_id_from_url(str(candidate.get("url") or ""))
                        or ""
                    )
                    if ad_id and ad_id not in seen_ids:
                        seen_ids.add(ad_id)
                        found_ads.append(candidate)
                start = max(idx + 1, end_idx)
    return found_ads


def _extract_olx_location_from_lines(lines: list[str]) -> str:
    """Identifica a linha de cidade/bairro dentro de um card OLX ignorando preço, km e hora."""
    cleaned = [re.sub(r"\s+", " ", ln or "").strip() for ln in lines if ln and ln.strip()]
    candidates: list[str] = []
    for ln in reversed(cleaned):
        low = ln.lower()
        if len(ln) < 3 or len(ln) > 90:
            continue
        if "r$" in low or _KM_RE.search(ln) or _OLX_TIMESTAMP_RE.match(ln):
            continue
        if re.fullmatch(r"[\d\s.,/|-]+", ln):
            continue
        if low in ("profissional", "destaque", "turbo", "super oferta", "patrocinado", "flex", "manual", "automático", "automatico"):
            continue
        if " - " in ln or "," in ln or any(uf in ln.upper().split() for uf in _OLX_UF_LIST):
            return ln
        if not any(b in ln.upper() for b in _SORTED_BRANDS):
            candidates.append(ln)
    return candidates[0] if candidates else ""


class _OlxCardBlockParser(HTMLParser):
    """Captura containers HTML reais de cards OLX (`<section>`, `<article>`, `<li>`, `<div>`)."""

    _CONTAINER_TAGS = frozenset({"section", "article", "li", "div"})

    def __init__(self, page_url: str) -> None:
        super().__init__()
        self.page_url = page_url
        self.candidates_by_id: dict[str, dict[str, Any]] = {}
        self._stack: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
        if tag in self._CONTAINER_TAGS:
            self._stack.append(
                {
                    "tag": tag,
                    "ad_ids": set(),
                    "primary_href": "",
                    "primary_title": "",
                    "headings": [],
                    "lines": [],
                    "images": [],
                    "cur_text": [],
                }
            )
        if not self._stack:
            return
        if tag == "a":
            href = attr_map.get("href", "")
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                resolved = urljoin(self.page_url, href)
                lower_href = resolved.lower()
                if "olx.com.br/" in lower_href or "/autos-e-pecas/" in lower_href:
                    ad_id = _extract_olx_ad_id_from_url(resolved)
                    if ad_id:
                        link_title = attr_map.get("title", "")
                        for frame in self._stack:
                            frame["ad_ids"].add(ad_id)
                            if not frame["primary_href"]:
                                frame["primary_href"] = resolved
                            if link_title and not frame["primary_title"]:
                                frame["primary_title"] = link_title
        elif tag == "img":
            raw_srcset = attr_map.get("srcset", "")
            first_srcset = raw_srcset.split(",")[0].strip().split(" ")[0] if raw_srcset else ""
            for cand in (
                attr_map.get("data-src", ""),
                attr_map.get("data-lazy-src", ""),
                attr_map.get("data-original", ""),
                attr_map.get("src", ""),
                first_srcset,
            ):
                if cand:
                    resolved = urljoin(self.page_url, cand)
                    if _is_valid_photo_url(resolved):
                        for frame in self._stack:
                            if resolved not in frame["images"]:
                                frame["images"].append(resolved)
            alt = attr_map.get("alt", "")
            if alt:
                self._stack[-1]["headings"].append(alt)
        elif tag in ("p", "span", "div", "li", "h1", "h2", "h3", "h4", "strong"):
            self._flush_text_to_stack()

    def _flush_text_to_stack(self) -> None:
        if not self._stack:
            return
        buf = self._stack[-1]["cur_text"]
        if not buf:
            return
        line = re.sub(r"\s+", " ", unescape("".join(buf))).strip()
        buf.clear()
        if line:
            for frame in self._stack:
                frame["lines"].append(line)

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        if tag in ("p", "span", "div", "li", "h1", "h2", "h3", "h4", "strong", "a"):
            self._flush_text_to_stack()
        if tag in self._CONTAINER_TAGS and self._stack[-1]["tag"] == tag:
            frame = self._stack.pop()
            if len(frame["ad_ids"]) == 1 and frame["primary_href"]:
                ad_id = next(iter(frame["ad_ids"]))
                score = len(frame["lines"]) + len(frame["images"]) * 2 + (
                    5 if any("R$" in ln for ln in frame["lines"]) else 0
                )
                prev = self.candidates_by_id.get(ad_id)
                if prev is None or score > prev["score"]:
                    frame["score"] = score
                    frame["ad_id"] = ad_id
                    self.candidates_by_id[ad_id] = frame

    def handle_data(self, data: str) -> None:
        if self._stack and data:
            self._stack[-1]["cur_text"].append(data)


def _extract_olx_ads_from_plain_text(text: str, base_url: str) -> list[dict[str, Any]]:
    """Fallback para texto puro colado via Ctrl+A -> Ctrl+C sem HTML."""
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in (text or "").splitlines() if ln and ln.strip()]
    if not lines:
        return []

    price_indices = [idx for idx, ln in enumerate(lines) if _PRICE_RE.search(ln)]
    if not price_indices:
        return []

    ads: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for pos, p_idx in enumerate(price_indices):
        prev_p = price_indices[pos - 1] if pos > 0 else -1
        next_p = price_indices[pos + 1] if pos + 1 < len(price_indices) else len(lines)
        start = max(prev_p + 1, p_idx - 3)
        end = min(next_p, p_idx + 6)
        block_lines = lines[start:end]
        joined = " · ".join(block_lines)

        has_vehicle_signal = bool(
            _YEAR_SINGLE_RE.search(joined)
            or _KM_RE.search(joined)
            or any(b in joined.upper() for b in _SORTED_BRANDS)
        )
        if not has_vehicle_signal:
            continue

        title = ""
        for cand in block_lines[: max(1, p_idx - start + 1)]:
            if _PRICE_RE.search(cand) or _OLX_TIMESTAMP_RE.match(cand) or _KM_RE.search(cand):
                continue
            if any(b in cand.upper() for b in _SORTED_BRANDS) or len(cand) >= 8:
                title = cand
                break
        if not title:
            continue

        price_cents = _parse_price_cents(lines[p_idx])
        loc_line = _extract_olx_location_from_lines(block_lines)
        stable_key = hashlib.sha1(f"{title}|{price_cents}|{loc_line}".encode()).hexdigest()[:12]
        if stable_key in seen_keys:
            continue
        seen_keys.add(stable_key)
        is_prof = any(
            tok in joined.lower() for tok in ("profissional", "concessionária", "concessionaria", "loja oficial")
        )
        ads.append(
            {
                "listId": f"txt-{stable_key}",
                "subject": title,
                "price": price_cents / 100 if price_cents > 0 else 0,
                "url": base_url,
                "location": loc_line,
                "professionalAd": is_prof,
                "rawText": joined,
            }
        )
    return ads


def _extract_olx_ad_id_from_url(url: str | None) -> str | None:
    if not url:
        return None
    m = _OLX_AD_ID_RE.search(url)
    if m:
        return m.group(1)
    digits = re.findall(r"\d{7,12}", url)
    return digits[-1] if digits else None


def _collect_olx_raw_ads_from_block(
    raw_block: str,
    base_url: str,
) -> tuple[list[dict[str, Any]], str]:
    """Extrai lista bruta de anúncios OLX de JSON do Snippet ou HTML F12."""
    text = (raw_block or "").lstrip("\ufeff \t\r\n")
    if not text:
        return [], base_url

    if text.startswith(("{", "[")):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, Mapping) and (
            "nextData" in parsed or "domCards" in parsed or parsed.get("source") == "olx_next_data"
        ):
            page_url = str(parsed.get("url") or base_url).strip() or base_url
            next_data = parsed.get("nextData")
            dom_cards = parsed.get("domCards")
            next_ads = _find_olx_ads_in_payload(next_data) if isinstance(next_data, (dict, list)) else []
            dom_ads = (
                [dict(c) for c in dom_cards if _looks_like_olx_ad_dict(c)]
                if isinstance(dom_cards, list)
                else []
            )
            if dom_ads and next_ads:
                url_page = parse_qs(urlparse(page_url).query).get("o", [None])[0]
                next_page = None
                if isinstance(next_data, Mapping):
                    q = next_data.get("query")
                    if isinstance(q, Mapping) and q.get("o") is not None:
                        next_page = str(q.get("o"))
                next_ids = {
                    str(a.get("listId") or a.get("adId") or _extract_olx_ad_id_from_url(a.get("url")) or "")
                    for a in next_ads
                } - {""}
                dom_ids = {
                    str(a.get("listId") or a.get("adId") or _extract_olx_ad_id_from_url(a.get("url")) or "")
                    for a in dom_ads
                } - {""}
                page_mismatch = bool(url_page and url_page != "1" and url_page != next_page)
                disjoint = bool(next_ids and dom_ids and len(next_ids & dom_ids) == 0)
                if page_mismatch or disjoint:
                    return dom_ads, page_url
            if next_ads:
                return next_ads, page_url
            return dom_ads, page_url
        if parsed is not None:
            return _find_olx_ads_in_payload(parsed), base_url

    next_data = _extract_olx_next_data_from_html(text)
    if next_data is not None:
        next_ads = _find_olx_ads_in_payload(next_data)
        if next_ads:
            return next_ads, base_url

    next_f_ads = _extract_olx_next_f_ads(text)
    if next_f_ads:
        return next_f_ads, base_url

    # Fallback para containers HTML reais da OLX (section/article/li/div)
    block_parser = _OlxCardBlockParser(base_url)
    try:
        block_parser.feed(text)
        block_parser.close()
    except Exception:
        pass

    fallback_ads: list[dict[str, Any]] = []
    for ad_id, card in block_parser.candidates_by_id.items():
        href = str(card.get("primary_href") or "").strip()
        lines = [ln for ln in (card.get("lines") or []) if ln]
        combined = " · ".join(lines)
        price_cents = _parse_price_cents(combined)
        if price_cents <= 0 and not _YEAR_SINGLE_RE.search(combined):
            continue

        title = str(card.get("primary_title") or "").strip()
        if not title:
            for ln in lines:
                if (
                    not _PRICE_RE.search(ln)
                    and not _KM_RE.search(ln)
                    and not _OLX_TIMESTAMP_RE.match(ln)
                    and len(ln) >= 5
                ):
                    title = ln
                    break
        loc_text = _extract_olx_location_from_lines(lines)
        is_prof = any(
            tok in combined.lower()
            for tok in ("profissional", "concessionária", "concessionaria", "loja oficial")
        )
        fallback_ads.append(
            {
                "listId": ad_id,
                "subject": title or f"Veículo {ad_id}",
                "price": price_cents / 100 if price_cents > 0 else 0,
                "url": href,
                "location": loc_text,
                "professionalAd": is_prof,
                "images": [{"original": img} for img in (card.get("images") or [])],
                "rawText": combined,
            }
        )
    if fallback_ads:
        return fallback_ads, base_url

    if "<html" not in text[:512].lower() and "<div" not in text[:512].lower() and "<section" not in text[:512].lower():
        plain_ads = _extract_olx_ads_from_plain_text(text, base_url)
        if plain_ads:
            return plain_ads, base_url

    return [], base_url


def _is_olx_professional_ad(ad: Mapping[str, Any]) -> bool:
    if ad.get("professionalAd") is True or ad.get("isProfessional") is True:
        return True
    for key in ("sellerType", "accountType", "advertiserType", "publisherType"):
        val = str(ad.get(key) or "").strip().lower()
        if val in _OLX_PROF_TYPES:
            return True
    for nested_key in ("user", "seller", "advertiser"):
        nested = ad.get(nested_key)
        if isinstance(nested, Mapping):
            if nested.get("professionalAd") is True or nested.get("isProfessional") is True:
                return True
            n_type = str(nested.get("type") or nested.get("accountType") or "").strip().lower()
            if n_type in _OLX_PROF_TYPES:
                return True
    for list_key in ("tags", "badges"):
        entries = ad.get(list_key)
        if isinstance(entries, list):
            for entry in entries:
                label = (
                    str(entry.get("label") or entry.get("name") or "")
                    if isinstance(entry, Mapping)
                    else str(entry or "")
                ).lower()
                if any(tok in label for tok in ("profissional", "loja", "concessionaria", "concessionária")):
                    return True
    return False


def _extract_olx_location(ad: Mapping[str, Any]) -> tuple[str | None, str | None, str | None]:
    loc = ad.get("location")
    if isinstance(loc, Mapping):
        city = str(
            loc.get("municounty") or loc.get("municipality") or loc.get("city") or ""
        ).strip() or None
        neighborhood = str(
            loc.get("neighbourhood") or loc.get("neighborhood") or loc.get("zone") or ""
        ).strip() or None
        state_uf = str(loc.get("state") or loc.get("uf") or "").strip().upper()[:2] or None
        if city or state_uf:
            return city, neighborhood, state_uf

    details = ad.get("locationDetails")
    if isinstance(details, Mapping):
        city = str(
            details.get("municipality") or details.get("municounty") or details.get("city") or ""
        ).strip() or None
        neighborhood = str(
            details.get("neighbourhood") or details.get("neighborhood") or details.get("zone") or ""
        ).strip() or None
        state_uf = str(details.get("uf") or details.get("state") or "").strip().upper()[:2] or None
        if city or state_uf:
            return city, neighborhood, state_uf

    raw_str = str(
        loc if isinstance(loc, str) else ad.get("locationText") or ad.get("municipality") or ""
    ).strip()
    if not raw_str:
        top_city = str(ad.get("city") or ad.get("municipality") or "").strip() or None
        top_neigh = str(ad.get("neighbourhood") or ad.get("neighborhood") or "").strip() or None
        top_uf = str(ad.get("uf") or ad.get("state") or "").strip().upper()[:2] or None
        return top_city, top_neigh, top_uf

    state_uf = None
    uf_match = re.search(r"(?:^|[,\-\s/])([A-Z]{2})\s*$", raw_str.upper())
    if uf_match and uf_match.group(1) in _OLX_UF_LIST:
        state_uf = uf_match.group(1)
        raw_str = raw_str[: uf_match.start()].strip(" ,-/")

    parts = [p.strip() for p in re.split(r"[,·|\-]+", raw_str) if p.strip()]
    city = parts[0] if parts else None
    neighborhood = parts[1] if len(parts) > 1 else None
    return city, neighborhood, state_uf


def _matches_olx_region(
    city: str | None,
    neighborhood: str | None,
    state_uf: str | None,
    target_state: str | None,
    target_cities: list[str],
) -> bool:
    norm_target_state = _norm_geo_text(target_state)
    norm_ad_state = _norm_geo_text(state_uf)
    if norm_target_state and norm_ad_state and norm_ad_state != norm_target_state:
        return False
    if not target_cities:
        return True
    geo_candidates = [
        _norm_geo_text(val) for val in (city, neighborhood) if val and _norm_geo_text(val)
    ]
    if not geo_candidates:
        return False
    for norm_val in geo_candidates:
        if any(norm_val == tc or norm_val.startswith(f"{tc} ") for tc in target_cities):
            return True
    return False


_OLX_THUMB_UPGRADE_RE = re.compile(
    r"^(https?://img\.olx\.com\.br)/thumbs\d*x\d*/(.+)$",
    re.IGNORECASE,
)


def _extract_olx_properties_map(raw_props: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if isinstance(raw_props, Mapping):
        for k, v in raw_props.items():
            if v is not None and str(v).strip():
                result[_norm_feed_key(str(k))] = str(v).strip()
        return result
    if isinstance(raw_props, list):
        for entry in raw_props:
            if not isinstance(entry, Mapping):
                continue
            key = _norm_feed_key(str(entry.get("name") or entry.get("label") or ""))
            val = entry.get("value")
            if key and val is not None and str(val).strip():
                result[key] = str(val).strip()
    return result


def _normalize_brazilian_phone_digits(raw: str | None, *, require_valid_ddd: bool = True) -> str | None:
    """Normaliza dígitos de telefone/WhatsApp brasileiro (10 ou 11 dígitos) para exibição."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) in (12, 13) and digits.startswith("55"):
        digits = digits[2:]
    if len(digits) not in (10, 11):
        return None
    ddd = digits[:2]
    local = digits[2:]
    if require_valid_ddd and (ddd[0] == "0" or ddd[1] == "0"):
        return None
    if len(set(local)) <= 2:
        return None
    if len(digits) == 11 and local[0] != "9":
        return None
    if len(digits) == 10 and local[0] not in "23456789":
        return None
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"


_OLX_TEXT_FORMATTED_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?55[\s.-]?)?"
    r"(?:\(\d{2}\)\s*(?:9[\s.-]?)?\d{4}|\d{2}[\s.-]+(?:9[\s.-]?)?\d{4})"
    r"[\s.-]*\d{4}(?!\d)"
)
_OLX_TEXT_CONTEXT_PHONE_RE = re.compile(
    r"(?:whats(?:app)?|zap|wpp|fone|telefone|celular|cel|tel|contato|falar|chamar|ligar|tratar)"
    r"[^\d\n]{0,20}((?:\+?55[\s.-]?)?[1-9]{2}9\d{8})(?!\d)",
    re.IGNORECASE,
)


def _extract_brazilian_phone_contact(text: str | None) -> str | None:
    """Extrai telefone/WhatsApp brasileiro de texto livre evitando falsos positivos numéricos."""
    raw = str(text or "").strip()
    if not raw:
        return None
    cleaned = re.sub(r"https?://\S+", " ", raw)
    for match in _OLX_TEXT_FORMATTED_PHONE_RE.finditer(cleaned):
        formatted = _normalize_brazilian_phone_digits(match.group(0))
        if formatted:
            return formatted[:80]
    for match in _OLX_TEXT_CONTEXT_PHONE_RE.finditer(cleaned):
        formatted = _normalize_brazilian_phone_digits(match.group(1))
        if formatted:
            return formatted[:80]
    return None


def _extract_olx_seller_contact(
    ad: Mapping[str, Any],
    *,
    text_sources: Iterable[str],
) -> str | None:
    """Captura contato do anunciante a partir do payload estruturado ou texto do anúncio OLX."""
    candidates: list[Any] = [
        ad.get("phone"),
        ad.get("phoneNumber"),
        ad.get("whatsapp"),
        ad.get("sellerPhone"),
        ad.get("contactPhone"),
        ad.get("contact"),
    ]
    user_obj = ad.get("user") or ad.get("seller")
    if isinstance(user_obj, Mapping):
        candidates.extend(
            [
                user_obj.get("phone"),
                user_obj.get("phoneNumber"),
                user_obj.get("whatsapp"),
                user_obj.get("contact"),
            ]
        )
    for cand in candidates:
        if isinstance(cand, Mapping):
            cand = cand.get("number") or cand.get("phone") or cand.get("whatsapp")
        if cand:
            normalized = _normalize_brazilian_phone_digits(str(cand))
            if normalized:
                return normalized[:80]
            via_text = _extract_brazilian_phone_contact(str(cand))
            if via_text:
                return via_text[:80]
    for chunk in text_sources:
        via_text = _extract_brazilian_phone_contact(chunk)
        if via_text:
            return via_text[:80]
    return None


def _normalize_olx_ad_to_item(
    ad: Mapping[str, Any],
    base_url: str,
    *,
    city: str | None,
    neighborhood: str | None,
    state_uf: str | None,
    is_professional: bool,
) -> ExtractedVehicleItem | None:
    title = str(ad.get("subject") or ad.get("title") or ad.get("name") or "").strip()
    raw_url = str(ad.get("url") or ad.get("permalink") or "").strip()
    external_url = urljoin(base_url, raw_url)[:500] if raw_url else None
    raw_id = ad.get("listId") or ad.get("adId") or ad.get("id") or _extract_olx_ad_id_from_url(external_url)
    ext_id_suffix = str(raw_id or "").strip()
    if not ext_id_suffix:
        ext_id_suffix = _extract_id_from_url(external_url or "", title)
    if not ext_id_suffix:
        return None
    ext_id = ext_id_suffix if ext_id_suffix.startswith("olx-") else f"olx-{ext_id_suffix}"

    props = _extract_olx_properties_map(ad.get("properties"))
    raw_brand = props.get("vehicle_brand") or props.get("brand") or props.get("marca")
    raw_model = props.get("vehicle_model") or props.get("car_model") or props.get("model") or props.get("modelo")
    raw_version = props.get("vehicle_version") or props.get("version") or props.get("cartype")

    brand = _clean_autoconf_brand(raw_brand) if raw_brand else ""
    model = (raw_model or "").strip()
    version = (raw_version or "").strip() or None

    if brand and model:
        if not version and " " in model:
            parts = model.split(" ", 1)
            model = parts[0].strip()
            version = parts[1].strip() or None
    else:
        parsed_b, parsed_m, parsed_v = _split_brand_model_version(title)
        brand = brand or parsed_b
        model = model or parsed_m
        version = version or parsed_v

    if not brand or not model:
        return None

    raw_year = (
        props.get("regdate")
        or props.get("reg_date")
        or props.get("year")
        or props.get("model_year")
        or props.get("ano")
        or title
    )
    mfg_yr, mod_yr = _parse_years(str(raw_year))
    if mfg_yr is None and mod_yr is None and title:
        mfg_yr, mod_yr = _parse_years(title)

    raw_km = props.get("mileage") or props.get("km") or props.get("quilometragem")
    mileage_km = _parse_feed_int(raw_km) if raw_km else _parse_km(f"{title} {ad.get('rawText') or ''}")

    asking_price_cents = _parse_feed_price_cents(ad.get("price") or ad.get("priceValue"))

    color = (props.get("carcolor") or props.get("color") or props.get("cor") or "").strip()[:60] or None
    fuel = (props.get("fuel") or props.get("combustivel") or "").strip()[:60] or None
    transmission = (props.get("gearbox") or props.get("transmission") or props.get("cambio") or "").strip()[:60] or None

    plate = None
    raw_plate = props.get("plate") or props.get("placa")
    if raw_plate:
        plate = re.sub(r"[^A-Z0-9]", "", raw_plate.upper())[:16] or None
    else:
        pm = _OLX_PLATE_RE.search(f"{title} {ad.get('description') or ''}")
        if pm:
            plate = re.sub(r"[^A-Z0-9]", "", pm.group(1).upper())[:16] or None

    photos: list[str] = []
    seen_photos: set[str] = set()
    raw_images = ad.get("images")
    if isinstance(raw_images, list):
        for img_entry in raw_images:
            if isinstance(img_entry, Mapping):
                cand = str(
                    img_entry.get("original")
                    or img_entry.get("originalWebp")
                    or img_entry.get("url")
                    or img_entry.get("src")
                    or ""
                ).strip()
            else:
                cand = str(img_entry or "").strip()
            if cand:
                resolved = urljoin(base_url, cand)
                up_match = _OLX_THUMB_UPGRADE_RE.match(resolved)
                if up_match:
                    upgraded = f"{up_match.group(1)}/images/{up_match.group(2)}"
                    if _is_valid_photo_url(upgraded) and upgraded not in seen_photos:
                        seen_photos.add(upgraded)
                        photos.append(upgraded)
                        if len(photos) >= 12:
                            break
                if _is_valid_photo_url(resolved) and resolved not in seen_photos:
                    seen_photos.add(resolved)
                    photos.append(resolved)
                    if len(photos) >= 12:
                        break
    thumb = str(ad.get("thumbnail") or "").strip()
    if thumb:
        resolved_thumb = urljoin(base_url, thumb)
        if _is_valid_photo_url(resolved_thumb) and resolved_thumb not in seen_photos and len(photos) < 12:
            photos.append(resolved_thumb)

    seller_name = None
    user_obj = ad.get("user") or ad.get("seller")
    if isinstance(user_obj, Mapping):
        seller_name = str(user_obj.get("name") or user_obj.get("fullName") or "").strip()[:160] or None
    if not seller_name:
        seller_name = str(
            ad.get("sellerName") or ad.get("accountName") or ad.get("advertiserName") or ""
        ).strip()[:160] or None

    seller_contact = _extract_olx_seller_contact(
        ad,
        text_sources=[
            str(ad.get("description") or ""),
            str(ad.get("body") or ""),
            title,
            str(ad.get("rawText") or ""),
        ],
    )

    loc_parts: list[str] = []
    if city:
        loc_parts.append(city)
    if neighborhood and _norm_geo_text(neighborhood) != _norm_geo_text(city):
        loc_parts.append(neighborhood)
    ext_location = " · ".join(loc_parts)
    if not ext_location and state_uf:
        ext_location = state_uf
    elif ext_location and state_uf and len(loc_parts) == 1:
        ext_location = f"{ext_location} - {state_uf}"

    desc = str(ad.get("description") or title or "").strip()[:4000] or None

    return ExtractedVehicleItem(
        external_id=ext_id[:160],
        brand=brand[:80],
        model=model[:120],
        version=version[:160] if version else None,
        manufacture_year=mfg_yr,
        model_year=mod_yr,
        asking_price_cents=asking_price_cents,
        mileage_km=mileage_km,
        color=color,
        fuel=fuel,
        transmission=transmission,
        vehicle_type=_infer_vehicle_type(brand, model, external_url or ""),
        external_url=external_url,
        description=desc,
        photo_urls=photos,
        plate=plate,
        external_seller_name=seller_name,
        external_seller_contact=seller_contact,
        external_seller_type="professional" if is_professional else "private",
        external_location=ext_location[:160] if ext_location else None,
    )


def extract_olx_catalog_from_contents(
    raw_contents: Iterable[str],
    source_url: str,
    *,
    target_state: str | None = None,
    target_city_spec: str | None = None,
    seller_filter: str = "private",
) -> tuple[ExtractedCatalogResult, OlxExtractionStats]:
    """Extrai catálogo regional da OLX a partir de 1 ou mais páginas (Snippet JSON ou HTML F12)."""
    target_cities = _parse_target_cities(target_city_spec)
    eff_seller_filter = seller_filter if seller_filter in ("private", "all", "professional") else "private"
    stats = OlxExtractionStats()
    vehicles: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()
    final_url = source_url

    for block in raw_contents:
        clean_block = (block or "").strip()
        if not clean_block:
            continue
        raw_ads, block_url = _collect_olx_raw_ads_from_block(clean_block, source_url)
        final_url = block_url or final_url
        if not raw_ads:
            continue
        stats.pages_parsed += 1
        for ad in raw_ads:
            stats.raw_ads_found += 1
            is_prof = _is_olx_professional_ad(ad)
            if eff_seller_filter == "private" and is_prof:
                stats.filtered_professional += 1
                continue
            if eff_seller_filter == "professional" and not is_prof:
                continue

            city, neighborhood, state_uf = _extract_olx_location(ad)
            if len(stats.sample_locations) < 5:
                loc_sample = " / ".join(p for p in (city, neighborhood, state_uf) if p) or "(vazio)"
                if loc_sample not in stats.sample_locations:
                    stats.sample_locations.append(loc_sample)
            if not _matches_olx_region(city, neighborhood, state_uf, target_state, target_cities):
                stats.filtered_out_of_region += 1
                continue

            item = _normalize_olx_ad_to_item(
                ad,
                block_url,
                city=city,
                neighborhood=neighborhood,
                state_uf=state_uf,
                is_professional=is_prof,
            )
            if item is None or item.external_id in seen_ids:
                continue
            seen_ids.add(item.external_id)
            vehicles.append(item)

    store_meta = ExtractedStoreMetadata(
        city=target_city_spec.strip()[:120] if target_city_spec and target_city_spec.strip() else None,
        state=target_state.strip().upper()[:10] if target_state and target_state.strip() else None,
    )
    return ExtractedCatalogResult(store=store_meta, vehicles=vehicles, final_url=final_url), stats
