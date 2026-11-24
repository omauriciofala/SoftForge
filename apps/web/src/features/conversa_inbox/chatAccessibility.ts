import { useEffect, useSyncExternalStore } from "react";

export const CHAT_FONT_SIZE_STORAGE_KEY = "softforge_conversa_chat_font_size_px";
export const CONVERSA_AGENT_CONFIG_UPDATED_EVENT = "softforge:conversa-agent-config-updated";

export const DEFAULT_CHAT_FONT_SIZE = 13;
export const MIN_CHAT_FONT_SIZE = 11;
export const MAX_CHAT_FONT_SIZE = 20;

export function clampChatFontSize(raw: unknown): number {
  const num = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(num)) return DEFAULT_CHAT_FONT_SIZE;
  const rounded = Math.round(num);
  return Math.min(MAX_CHAT_FONT_SIZE, Math.max(MIN_CHAT_FONT_SIZE, rounded));
}

function readStoredChatFontSize(): number {
  if (typeof window === "undefined") return DEFAULT_CHAT_FONT_SIZE;
  try {
    const raw = window.localStorage.getItem(CHAT_FONT_SIZE_STORAGE_KEY);
    if (raw === null || raw.trim() === "") return DEFAULT_CHAT_FONT_SIZE;
    return clampChatFontSize(raw);
  } catch {
    return DEFAULT_CHAT_FONT_SIZE;
  }
}

let cachedFontSize: number = readStoredChatFontSize();
const fontListeners = new Set<() => void>();
let storageListenerAttached = false;

function notifyFontListeners(): void {
  fontListeners.forEach((listener) => listener());
}

function ensureStorageListener(): void {
  if (storageListenerAttached || typeof window === "undefined") return;
  storageListenerAttached = true;
  window.addEventListener("storage", (event) => {
    if (event.key !== CHAT_FONT_SIZE_STORAGE_KEY) return;
    const next = readStoredChatFontSize();
    if (next !== cachedFontSize) {
      cachedFontSize = next;
      notifyFontListeners();
    }
  });
}

export function getChatFontSize(): number {
  const fresh = readStoredChatFontSize();
  if (fresh !== cachedFontSize) {
    cachedFontSize = fresh;
  }
  return cachedFontSize;
}

export function setChatFontSize(sizePx: number): number {
  const next = clampChatFontSize(sizePx);
  cachedFontSize = next;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(CHAT_FONT_SIZE_STORAGE_KEY, String(next));
    } catch {
      // Ignora erro de quota/privacidade mantendo estado em memória
    }
  }
  notifyFontListeners();
  return next;
}

export function increaseChatFontSize(): number {
  return setChatFontSize(getChatFontSize() + 1);
}

export function decreaseChatFontSize(): number {
  return setChatFontSize(getChatFontSize() - 1);
}

export function resetChatFontSize(): number {
  return setChatFontSize(DEFAULT_CHAT_FONT_SIZE);
}

function subscribeFontSize(listener: () => void): () => void {
  ensureStorageListener();
  fontListeners.add(listener);
  return () => {
    fontListeners.delete(listener);
  };
}

export function useChatFontSize(): number {
  const size = useSyncExternalStore(
    subscribeFontSize,
    getChatFontSize,
    () => DEFAULT_CHAT_FONT_SIZE
  );

  useEffect(() => {
    const synced = readStoredChatFontSize();
    if (synced !== cachedFontSize) {
      cachedFontSize = synced;
      notifyFontListeners();
    }
  }, []);

  return size;
}

export function emitConversaAgentConfigUpdated(isEnabled: boolean): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<{ isEnabled: boolean }>(CONVERSA_AGENT_CONFIG_UPDATED_EVENT, {
      detail: { isEnabled },
    })
  );
}

export function subscribeConversaAgentConfigUpdated(
  onUpdate: (isEnabled: boolean) => void
): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = (event: Event) => {
    const detail = (event as CustomEvent<{ isEnabled?: boolean }>).detail;
    if (typeof detail?.isEnabled === "boolean") {
      onUpdate(detail.isEnabled);
    }
  };
  window.addEventListener(CONVERSA_AGENT_CONFIG_UPDATED_EVENT, handler);
  return () => {
    window.removeEventListener(CONVERSA_AGENT_CONFIG_UPDATED_EVENT, handler);
  };
}
