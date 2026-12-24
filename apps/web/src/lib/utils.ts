import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Identifica se a aplicação está rodando em ambiente de desenvolvimento (`dev-*`, `dev2-*`, `dev.*`, `dev2.*` ou `localhost`).
 * Quando promovido para produção (`sf.redepronta.com` via `/sf-atualiza-prod`), retorna `false`.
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

const DEV2_HYPHEN_HOSTS = new Set([
  "sf.redepronta.com",
  "sf.agy1.redepronta.com",
  "skills.redepronta.com",
  "skills.agy1.redepronta.com",
  "docs.redepronta.com",
  "docs.agy1.redepronta.com",
  "conversa.redepronta.com",
  "conversa.agy1.redepronta.com",
  "rdo.redepronta.com",
  "rdo.agy1.redepronta.com",
  "carroz.redepronta.com",
  "carroz.agy1.redepronta.com",
]);

/**
 * Resolve a URL da versão de desenvolvimento (`https://dev2-<host>` na 2ª Geração ou `https://dev-<host>`)
 * quando rodando em produção. Retorna `null` quando já estiver em ambiente de desenvolvimento (`dev-*`, `dev2-*`, `localhost`, etc.).
 * Aceita override opcional via `overrideUrl` ou variável de build `VITE_DEV_URL`.
 */
export function resolveDevelopmentEnvironmentUrl(
  hostname?: string,
  protocol?: string,
  overrideUrl?: string
): string | null {
  if (isDevelopmentEnvironment(hostname)) {
    return null;
  }

  const rawOverride =
    overrideUrl !== undefined
      ? overrideUrl
      : typeof import.meta !== "undefined"
        ? (import.meta.env?.VITE_DEV_URL as string | undefined) || ""
        : "";
  const trimmedOverride = rawOverride.trim();
  if (/^https?:\/\//i.test(trimmedOverride)) {
    return trimmedOverride.replace(/\/+$/, "");
  }

  const rawHost =
    hostname !== undefined
      ? hostname
      : typeof window !== "undefined" && window.location
        ? window.location.hostname
        : "";
  const host = (rawHost || "").trim().toLowerCase().replace(/^www\./, "");
  if (!host) {
    return null;
  }

  const rawProtocol =
    protocol !== undefined
      ? protocol
      : typeof window !== "undefined" && window.location && window.location.protocol
        ? window.location.protocol
        : "https:";
  const safeProtocol = rawProtocol === "http:" ? "http:" : "https:";
  if (DEV2_HYPHEN_HOSTS.has(host)) {
    return `${safeProtocol}//dev2-${host}`;
  }
  if (host === "valedasmesas.com" || host === "app.valedasmesas.com") {
    return `${safeProtocol}//dev2.${host}`;
  }
  return `${safeProtocol}//dev-${host}`;
}

export function slugifyIdentifier(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}
