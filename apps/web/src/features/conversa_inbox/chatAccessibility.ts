export {
  CHAT_FONT_SIZE_STORAGE_KEY,
  DEFAULT_CHAT_FONT_SIZE,
  MIN_CHAT_FONT_SIZE,
  MAX_CHAT_FONT_SIZE,
  clampChatFontSize,
  getChatFontSize,
  setChatFontSize,
  increaseChatFontSize,
  decreaseChatFontSize,
  resetChatFontSize,
  useChatFontSize,
} from "@/components/ui/chat-accessibility";

export const CONVERSA_AGENT_CONFIG_UPDATED_EVENT = "softforge:conversa-agent-config-updated";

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
