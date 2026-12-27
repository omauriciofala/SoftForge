import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Identifica se a aplicação está rodando em ambiente de desenvolvimento (`dev-*`, `dev.*` ou `localhost`).
 */
export function isDevelopmentEnvironment(hostname?: string): boolean {
  const rawHost =
    hostname !== undefined
      ? hostname
      : typeof window !== "undefined" && window.location
        ? window.location.hostname
        : "";
  const host = (rawHost || "").trim().toLowerCase();
  if (!host) {
    return Boolean(import.meta.env?.DEV);
  }
  return (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "0.0.0.0" ||
    host.startsWith("dev-") ||
    host.startsWith("dev2-") ||
    host.startsWith("dev.") ||
    host.startsWith("dev2.") ||
    host.includes(".dev-") ||
    host.includes(".dev2-") ||
    host.includes("-dev.") ||
    host.includes("-dev2.")
  );
}

const ENV_PREFIX = "(?:(?:dev|val)\\d*-)?";
const PRODUCT_HOST_RE = new RegExp(
  `^(${ENV_PREFIX})(sf|softforge|docs|skills|carroz|rdo|conversa)\\.(.+)$`
);

export type SatelliteName = "sf" | "docs" | "skills" | "carroz" | "rdo";

function readHostname(hostname?: string): string {
  const raw = hostname ?? (typeof window !== "undefined" ? window.location?.hostname : "");
  return (raw || "").trim().toLowerCase().split(":")[0];
}

export function isLocalHostname(hostname?: string): boolean {
  return ["", "localhost", "127.0.0.1", "0.0.0.0"].includes(readHostname(hostname));
}

/** Indica se o endereço atual é o do satélite (`docs.exemplo.com`, `val2-docs.exemplo.com`). */
export function isSatelliteHostname(name: SatelliteName, hostname?: string): boolean {
  return readHostname(hostname).match(PRODUCT_HOST_RE)?.[2] === name;
}

/**
 * Endereço de um satélite da mesma instalação: `sf.exemplo.com` -> `docs.exemplo.com`.
 * Um domínio próprio recebe o satélite como subdomínio. Retorna `null` em `localhost`.
 */
export function resolveSatelliteOrigin(name: SatelliteName, hostname?: string): string | null {
  const host = readHostname(hostname).replace(/^www\./, "");
  if (isLocalHostname(host)) return null;
  const isCurrentHost = readHostname() === readHostname(hostname);
  const protocol = isCurrentHost && window.location.protocol === "http:" ? "http:" : "https:";
  const match = host.match(PRODUCT_HOST_RE);
  return match
    ? `${protocol}//${match[1]}${name}.${match[3]}`
    : `${protocol}//${name}.${host}`;
}

export function slugifyIdentifier(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}
