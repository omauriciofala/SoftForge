"""Extratores HTTP determinísticos para Vitrines Externas do módulo Carroz.

Permite captar catálogos de plataformas conhecidas (`autocerto`, `autoconf`, `multipla`)
diretamente no Worker Arq sem ocupar a fila serial de agentes de IA.
Respeita estritamente proteções WAF/CAPTCHA (nunca tenta burlar/contornar).
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
from collections.abc import Mapping
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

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
_WA_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?[^\"']*phone=)(\+?\d{10,15})", re.IGNORECASE)
_TEL_RE = re.compile(r"tel:(\+?\d[\d\s().-]{7,20})", re.IGNORECASE)
_MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", re.IGNORECASE)
_IG_RE = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,60})", re.IGNORECASE)
_AUTOCERTO_PHOTO_RE = re.compile(
    r"https?://[^\"'<>\s]+autocerto\.com/fotos/\d+/\d+/[^\"'<>\s]+\.(?:jpg|jpeg|png|webp)(?:\?[^\"'<>\s]+)?",
    re.IGNORECASE,
)
_CARRO57_PHOTO_RE = re.compile(
    r"https?://[^\"'<>\s]+carro57\.com\.br/[^\"'<>\s]+\.(?:jpg|jpeg|png|webp)(?:\?[^\"'<>\s]+)?",
    re.IGNORECASE,
)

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


def validate_public_http_url(url: str) -> str:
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
    return candidate[:500]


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
    txt = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", unescape(txt)).strip()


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

    wa_match = _WA_RE.search(html or "")
    whatsapp = re.sub(r"\D", "", wa_match.group(1))[:20] if wa_match else None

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
    script_re = re.compile(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        re.IGNORECASE | re.DOTALL,
    )
    for match in script_re.finditer(html or ""):
        raw_json = (match.group(1) or "").strip()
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


def _extract_autocerto_result_items(html: str, page_url: str) -> list[ExtractedVehicleItem]:
    blocks = re.split(
        r'<div[^>]+class=["\'](?:[^"\']*\s)?result-item(?:\s[^"\']*)?["\'][^>]*>',
        html or "",
        flags=re.IGNORECASE,
    )
    if len(blocks) <= 1:
        return []

    items: list[ExtractedVehicleItem] = []
    seen_ids: set[str] = set()

    for block in blocks[1:]:
        link_match = re.search(
            r'<a[^>]+href=["\']([^"\']*?/Veiculo/[^"\']+)["\']',
            block,
            re.IGNORECASE,
        )
        if not link_match:
            continue
        external_url = urljoin(page_url, unescape(link_match.group(1).strip()))

        brand_m = re.search(
            r'<small[^>]+class=["\'][^"\']*vehicle-brand-name[^"\']*["\'][^>]*>(.*?)</small>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        model_m = re.search(
            r'<strong[^>]+class=["\'][^"\']*vehicle-brand-model[^"\']*["\'][^>]*>(.*?)</strong>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        sub_m = re.search(
            r'<h4[^>]+class=["\'][^"\']*result-item-sub-title[^"\']*["\'][^>]*>(.*?)</h4>',
            block,
            re.IGNORECASE | re.DOTALL,
        )

        brand = _strip_tags(brand_m.group(1)) if brand_m else ""
        model = _strip_tags(model_m.group(1)) if model_m else ""
        version = _strip_tags(sub_m.group(1)) if sub_m else None
        if version == "":
            version = None

        if not brand or not model:
            alt_m = re.search(r'<img[^>]+alt=["\']([^"\']+)["\']', block, re.IGNORECASE)
            fallback_title = unescape(alt_m.group(1).strip()) if alt_m else f"{brand} {model}".strip()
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

        price_m = re.search(
            r'<div[^>]+class=["\'][^"\']*\bprice\b[^"\']*["\'][^>]*>(.*?)</div>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        asking_price_cents = _parse_price_cents(_strip_tags(price_m.group(1))) if price_m else 0

        fuel: str | None = None
        transmission: str | None = None
        color: str | None = None
        mileage_km = 0
        mfg_yr: int | None = None
        mod_yr: int | None = None

        for spec_m in re.finditer(
            r'<span[^>]+class=["\'][^"\']*\bvc-spec\b[^"\']*["\'][^>]*>.*?'
            r'<small[^>]*>(.*?)</small>.*?<strong[^>]*>(.*?)</strong>',
            block,
            re.IGNORECASE | re.DOTALL,
        ):
            label = _strip_tags(spec_m.group(1)).lower()
            val = _strip_tags(spec_m.group(2))
            if not val:
                continue
            if "combust" in label:
                fuel = val[:60]
            elif "câmbio" in label or "cambio" in label:
                transmission = val[:60]
            elif "km" in label:
                mileage_km = _parse_km(val)
            elif "ano" in label:
                mfg_yr, mod_yr = _parse_years(val)
            elif "cor" in label:
                color = val[:60]

        if mod_yr is None:
            mfg_yr, mod_yr = _parse_years(_strip_tags(block))

        photos: list[str] = []
        img_block_m = re.search(
            r'<div[^>]+class=["\'][^"\']*result-item-image[^"\']*["\'][^>]*>(.*?)</div>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        img_scope = img_block_m.group(1) if img_block_m else block
        for img_m in re.finditer(
            r'<img[^>]+(?:data-src|data-lazy|data-original|src)=["\']([^"\']+)["\']',
            img_scope,
            re.IGNORECASE,
        ):
            cand = urljoin(page_url, unescape(img_m.group(1).strip()))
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
        price_cents = _parse_price_cents(f"R$ {raw_price}") if raw_price else 0
        mfg_yr, mod_yr = _parse_years(card.get("data-year", ""))
        raw_km = re.sub(r"\D", "", card.get("data-km", ""))
        km = int(raw_km) if raw_km.isdigit() else 0
        fuel = unescape(card.get("data-fuel", "")).strip()[:60] or None

        photos: list[str] = []
        raw_img = unescape(card.get("data-imglink", "")).strip()
        if raw_img:
            resolved_img = urljoin(page_url, raw_img)
            if _is_valid_photo_url(resolved_img):
                photos.append(resolved_img)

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
                for photo_url in _AUTOCERTO_PHOTO_RE.findall(html):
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
                for u in _AUTOCERTO_PHOTO_RE.findall(detail_html)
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
                    for u in _CARRO57_PHOTO_RE.findall(detail_html)
                ]
                if carro57_raw:
                    found = _dedupe_carro57_urls(carro57_raw)

            if not found:
                for m_img in re.finditer(r'<img[^>]+(?:data-src|src)=["\']([^"\']+)["\']', detail_html, re.IGNORECASE):
                    cand = urljoin(final_detail_url, m_img.group(1).strip())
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
