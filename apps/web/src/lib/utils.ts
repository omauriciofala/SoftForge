import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Identifica se a aplicação está rodando em ambiente de desenvolvimento (`dev-*`, `dev.*` ou `localhost`).
 * Quando promovido para produção (`sf.redepronta.com` via `/atualizar-produção`), retorna `false`.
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
    host.startsWith("dev.") ||
    host.includes(".dev-") ||
    host.includes("-dev.")
  );
}

/**
 * Resolve a URL da versão de desenvolvimento (`https://dev-<host>`) quando rodando em produção.
 * Retorna `null` quando já estiver em ambiente de desenvolvimento (`dev-*`, `dev.*`, `localhost`, etc.).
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
