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
    if path_parts:
        candidate = path_parts[-1]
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


def extract_vehicles_from_html(
    html: str,
    page_url: str,
    platform_hint: str = "generic",
) -> list[ExtractedVehicleItem]:
    """Extrai catálogo de veículos via JSON-LD ou cards HTML das plataformas suportadas."""
    if not html:
        return []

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


async def _enrich_missing_photos(
    vehicles: list[ExtractedVehicleItem],
    client: httpx.AsyncClient,
) -> None:
    targets = [v for v in vehicles if not v.photo_urls and v.external_url][:20]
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
            ][:12]
            if not found:
                parser = _AnchorCardParser(final_detail_url)
                # fallback simples para tags <img> no detalhe
                for m_img in re.finditer(r'<img[^>]+(?:data-src|src)=["\']([^"\']+)["\']', detail_html, re.IGNORECASE):
                    cand = urljoin(final_detail_url, m_img.group(1).strip())
                    if _is_valid_photo_url(cand) and cand not in found:
                        found.append(cand)
                        if len(found) >= 12:
                            break
                _ = parser
            item.photo_urls = found

    await asyncio.gather(*(_fetch_detail(v) for v in targets))


async def fetch_and_extract_catalog(
    source_url: str,
    platform_hint: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> ExtractedCatalogResult:
    """Busca a vitrine via HTTP e extrai metadados da loja e catálogo de veículos."""
    if client is None:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as own_client:
            return await fetch_and_extract_catalog(source_url, platform_hint, client=own_client)

    html, final_url = await _fetch_html_with_redirects(source_url, client)
    store_meta = extract_store_metadata_from_html(html, final_url)
    vehicles = extract_vehicles_from_html(html, final_url, platform_hint)
    if not vehicles:
        raise FallbackToAgentRequired(
            "Nenhum veículo estruturado identificado pelo extrator HTTP."
        )
    await _enrich_missing_photos(vehicles, client)
    return ExtractedCatalogResult(store=store_meta, vehicles=vehicles, final_url=final_url)
