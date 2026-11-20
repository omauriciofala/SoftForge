import { useEffect } from "react";

export const EXCLUSIVE_MEDIA_CHANNEL_NAME = "softforge:conversa-exclusive-media";

interface ExclusiveMediaPlayMessage {
  type: "SOFTFORGE_EXCLUSIVE_MEDIA_PLAY";
  tabId: string;
}

function generateTabId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function isExclusiveMediaPlayMessage(data: unknown): data is ExclusiveMediaPlayMessage {
  if (typeof data !== "object" || data === null) return false;
  const candidate = data as Record<string, unknown>;
  return (
    candidate.type === "SOFTFORGE_EXCLUSIVE_MEDIA_PLAY" &&
    typeof candidate.tabId === "string"
  );
}

function isDecorativeThumbnail(el: HTMLMediaElement): boolean {
  return typeof HTMLVideoElement !== "undefined" && el instanceof HTMLVideoElement && el.muted && !el.controls;
}

const localTabId = generateTabId();
const playingElements = new Set<HTMLMediaElement>();
let activeConsumers = 0;
let broadcastChannel: BroadcastChannel | null = null;

function pauseAllOtherMediaInTab(exceptEl: HTMLMediaElement | null): void {
  const targetsToPause = new Set<HTMLMediaElement>();

  for (const el of playingElements) {
    if (el !== exceptEl) {
      targetsToPause.add(el);
    }
  }

  if (typeof document !== "undefined") {
    const allMedia = document.querySelectorAll<HTMLMediaElement>("audio, video");
    allMedia.forEach((el) => {
      if (el !== exceptEl && !el.paused) {
        targetsToPause.add(el);
      }
    });
  }

  for (const el of targetsToPause) {
    playingElements.delete(el);
    try {
      el.pause();
    } catch {
      // ignore playback interruption errors
    }
  }

  if (exceptEl === null) {
    playingElements.clear();
  }
}

function handlePlayCapture(event: Event): void {
  if (typeof HTMLMediaElement === "undefined") return;
  const target = event.target;
  if (!(target instanceof HTMLMediaElement)) return;
  if (isDecorativeThumbnail(target)) return;

  pauseAllOtherMediaInTab(target);
  playingElements.add(target);

  if (broadcastChannel) {
    try {
      const payload: ExclusiveMediaPlayMessage = {
        type: "SOFTFORGE_EXCLUSIVE_MEDIA_PLAY",
        tabId: localTabId,
      };
      broadcastChannel.postMessage(payload);
    } catch {
      // ignore closed/unavailable channel
    }
  }
}

function handleStopCapture(event: Event): void {
  if (typeof HTMLMediaElement === "undefined") return;
  const target = event.target;
  if (target instanceof HTMLMediaElement) {
    playingElements.delete(target);
  }
}

function attachGlobalListeners(): void {
  if (typeof document !== "undefined") {
    document.addEventListener("play", handlePlayCapture, true);
    document.addEventListener("pause", handleStopCapture, true);
    document.addEventListener("ended", handleStopCapture, true);
  }

  if (typeof BroadcastChannel !== "undefined" && !broadcastChannel) {
    try {
      const channel = new BroadcastChannel(EXCLUSIVE_MEDIA_CHANNEL_NAME);
      channel.onmessage = (event: MessageEvent<unknown>) => {
        if (!isExclusiveMediaPlayMessage(event.data)) return;
        if (event.data.tabId === localTabId) return;
        pauseAllOtherMediaInTab(null);
      };
      broadcastChannel = channel;
    } catch {
      broadcastChannel = null;
    }
  }
}

function detachGlobalListeners(): void {
  if (typeof document !== "undefined") {
    document.removeEventListener("play", handlePlayCapture, true);
    document.removeEventListener("pause", handleStopCapture, true);
    document.removeEventListener("ended", handleStopCapture, true);
  }

  if (broadcastChannel) {
    try {
      broadcastChannel.close();
    } catch {
      // ignore
    }
    broadcastChannel = null;
  }

  playingElements.clear();
}

/**
 * Coordena reprodução exclusiva de `<audio>` e `<video>` em todo o App Conversa
 * (incluindo modais/portais e outras abas via BroadcastChannel), pausando a mídia
 * anterior na posição atual sem zerar `currentTime`.
 */
export function useExclusiveMediaPlayback(): void {
  useEffect(() => {
    activeConsumers += 1;
    if (activeConsumers === 1) {
      attachGlobalListeners();
    }

    return () => {
      activeConsumers = Math.max(0, activeConsumers - 1);
      if (activeConsumers === 0) {
        detachGlobalListeners();
      }
    };
  }, []);
}
