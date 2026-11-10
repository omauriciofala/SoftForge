import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Identifica se a aplicação está rodando em ambiente de desenvolvimento (`dev-*`, `dev.*` ou `localhost`).
 * Quando promovido para produção (`softforge.redepronta.com` via `/atualizar-produção`), retorna `false`.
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
