const LOCAL_BASE = "https://softforge.invalid";
const SAFE_IMAGE_MIME_BY_EXT: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  gif: "image/gif",
};
const DATA_IMAGE_CAPTURE_RE = /^data:image\/(png|jpe?g|webp|gif);base64,([A-Za-z0-9+/=\s]+)$/i;

function hasControlChars(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return true;
  }
  return false;
}

function decodeSafe(part: string): string {
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

function sanitizeUrlHash(rawHash: string): string {
  if (!rawHash) return "";
  if (rawHash === "#") return "#";
  const body = rawHash.startsWith("#") ? rawHash.slice(1) : rawHash;
  return `#${encodeURIComponent(decodeSafe(body))}`;
}

function sanitizeUrlSearch(rawSearch: string): string {
  if (!rawSearch || rawSearch === "?") return "";
  const query = rawSearch.startsWith("?") ? rawSearch.slice(1) : rawSearch;
  const pairs = query
    .split("&")
    .filter((seg) => seg.length > 0)
    .map((seg) => {
      const eqIdx = seg.indexOf("=");
      if (eqIdx < 0) {
        return encodeURIComponent(decodeSafe(seg));
      }
      const k = seg.slice(0, eqIdx);
      const v = seg.slice(eqIdx + 1);
      return `${encodeURIComponent(decodeSafe(k))}=${encodeURIComponent(decodeSafe(v))}`;
    });
  return pairs.length > 0 ? `?${pairs.join("&")}` : "";
}

function cryptoRandomIndex(maxExclusive: number): number {
  if (maxExclusive <= 1) return 0;
  const cryptoObj = globalThis.crypto;
  if (!cryptoObj || typeof cryptoObj.getRandomValues !== "function") {
    throw new Error("Web Crypto API indisponível para geração segura de senha.");
  }
  const limit = Math.floor(0x100000000 / maxExclusive) * maxExclusive;
  const buf = new Uint32Array(1);
  let val = 0;
  do {
    cryptoObj.getRandomValues(buf);
    val = buf[0];
  } while (val >= limit);
  return val % maxExclusive;
}

export function generateSecurePassword(length = 12): string {
  const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const lower = "abcdefghijkmnopqrstuvwxyz";
  const digits = "23456789";
  const symbols = "@#$!";
  const all = upper + lower + digits + symbols;
  const pick = (chars: string) => chars[cryptoRandomIndex(chars.length)];
  const targetLen = Math.max(8, length);
  const parts = [pick(upper), pick(lower), pick(digits), pick(symbols)];
  while (parts.length < targetLen) {
    parts.push(pick(all));
  }
  for (let i = parts.length - 1; i > 0; i -= 1) {
    const j = cryptoRandomIndex(i + 1);
    [parts[i], parts[j]] = [parts[j], parts[i]];
  }
  return parts.join("");
}

export function sanitizeSafeHref(rawUrl?: string | null): string | null {
  if (!rawUrl) return null;
  const trimmed = rawUrl.trim();
  if (!trimmed || hasControlChars(trimmed)) return null;
  const lower = trimmed.toLowerCase();
  if (
    lower.startsWith("javascript:") ||
    lower.startsWith("vbscript:") ||
    lower.startsWith("data:") ||
    lower.startsWith("file:")
  ) {
    return null;
  }
  if (trimmed.startsWith("#")) {
    try {
      const rel = new URL(trimmed, LOCAL_BASE);
      if (rel.origin !== LOCAL_BASE) return null;
      return sanitizeUrlHash(rel.hash) || "#";
    } catch {
      return null;
    }
  }
  if (trimmed.startsWith("/")) {
    if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return null;
    try {
      const rel = new URL(trimmed, LOCAL_BASE);
      if (rel.origin !== LOCAL_BASE) return null;
      return `${rel.pathname}${sanitizeUrlSearch(rel.search)}${sanitizeUrlHash(rel.hash)}`;
    } catch {
      return null;
    }
  }
  try {
    const parsed = new URL(trimmed);
    if (
      parsed.protocol === "http:" ||
      parsed.protocol === "https:" ||
      parsed.protocol === "mailto:"
    ) {
      if (
        (parsed.protocol === "http:" || parsed.protocol === "https:") &&
        parsed.pathname === "/" &&
        !parsed.search &&
        !parsed.hash &&
        !trimmed.endsWith("/")
      ) {
        return parsed.origin;
      }
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

export function sanitizeSafeImageSrc(rawUrl?: string | null): string | null {
  if (!rawUrl) return null;
  const trimmed = rawUrl.trim();
  if (!trimmed || hasControlChars(trimmed)) return null;
  const lower = trimmed.toLowerCase();
  if (
    lower.startsWith("javascript:") ||
    lower.startsWith("vbscript:") ||
    lower.startsWith("file:")
  ) {
    return null;
  }
  if (trimmed.startsWith("/")) {
    if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return null;
    try {
      const rel = new URL(trimmed, LOCAL_BASE);
      if (rel.origin !== LOCAL_BASE) return null;
      return `${rel.pathname}${sanitizeUrlSearch(rel.search)}${sanitizeUrlHash(rel.hash)}`;
    } catch {
      return null;
    }
  }
  if (lower.startsWith("data:")) {
    const match = DATA_IMAGE_CAPTURE_RE.exec(trimmed);
    if (!match) return null;
    const mime = SAFE_IMAGE_MIME_BY_EXT[match[1].toLowerCase()];
    if (!mime) return null;
    const rawB64 = match[2].replace(/\s+/g, "");
    if (!rawB64) return null;
    const safeB64 = encodeURIComponent(rawB64)
      .replace(/%2B/g, "+")
      .replace(/%2F/g, "/")
      .replace(/%3D/g, "=");
    return `data:${mime};base64,${safeB64}`;
  }
  if (lower.startsWith("blob:")) {
    try {
      const inner = new URL(trimmed.slice(5));
      if (inner.protocol === "http:" || inner.protocol === "https:") {
        return `blob:${inner.toString()}`;
      }
    } catch {
      return null;
    }
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      if (parsed.pathname === "/" && !parsed.search && !parsed.hash && !trimmed.endsWith("/")) {
        return parsed.origin;
      }
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}
