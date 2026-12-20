import { useSyncExternalStore } from "react";
import {
  acceptVoiceCall,
  checkWorkspaceVoiceCallsEnabled,
  type ConversaCallItem,
  endVoiceCall,
  muteVoiceCall,
  rejectVoiceCall,
  startOutboundVoiceCall,
} from "../conversaCallsApi";
import {
  createRingtonePlayer,
  type RingtonePlayer,
  startWebRtcCallSession,
  type VoiceWebRtcSession,
} from "./voiceWebRtcEngine";

export interface VoiceCallsState {
  workspaceId: string | null;
  userId: string | null;
  enabled: boolean;
  voiceEnabled: boolean;
  activeCall: ConversaCallItem | null;
  incomingCalls: ConversaCallItem[];
  ringtoneMuted: boolean;
  webrtcState: string;
  busyAction: "outbound" | "accept" | "reject" | "end" | "mute" | null;
  errorMessage: string | null;
}

const ACTIVE_STATUSES = new Set(["ringing", "connecting", "active", "reconnecting"]);
const INCOMING_STATUSES = new Set(["ringing", "handoff_pending"]);
const RECONNECT_DELAYS_MS = [1000, 2000, 5000, 10000, 15000];

const INITIAL_STATE: VoiceCallsState = {
  workspaceId: null,
  userId: null,
  enabled: false,
  voiceEnabled: false,
  activeCall: null,
  incomingCalls: [],
  ringtoneMuted: false,
  webrtcState: "idle",
  busyAction: null,
  errorMessage: null,
};

let state: VoiceCallsState = { ...INITIAL_STATE };
const listeners = new Set<() => void>();

let sseAbort: AbortController | null = null;
let sseReconnectTimer: number | null = null;
let sseAttempt = 0;
let webrtcSession: VoiceWebRtcSession | null = null;
let ringtone: RingtonePlayer | null = null;

function emit() {
  listeners.forEach((listener) => listener());
}

function setState(patch: Partial<VoiceCallsState>) {
  state = { ...state, ...patch };
  syncRingtone();
  emit();
}

function syncRingtone() {
  const shouldRing = state.incomingCalls.length > 0 && !state.activeCall;
  if (shouldRing) {
    if (!ringtone) {
      ringtone = createRingtonePlayer();
    }
    ringtone.setMuted(state.ringtoneMuted);
    ringtone.start();
  } else if (ringtone) {
    ringtone.stop();
  }
}

function cleanupWebRtc() {
  if (webrtcSession) {
    webrtcSession.stop();
    webrtcSession = null;
  }
}

function stopSseLoop() {
  if (sseReconnectTimer !== null) {
    if (typeof window !== "undefined") {
      window.clearTimeout(sseReconnectTimer);
    }
    sseReconnectTimer = null;
  }
  if (sseAbort) {
    sseAbort.abort();
    sseAbort = null;
  }
}

function isCallOwnedByCurrentUser(call: ConversaCallItem): boolean {
  return Boolean(state.userId && call.operator_user_id && call.operator_user_id === state.userId);
}

function applySnapshot(calls: ConversaCallItem[]) {
  const nextIncoming: ConversaCallItem[] = [];
  let nextActive: ConversaCallItem | null = state.activeCall;

  for (const call of calls) {
    if (ACTIVE_STATUSES.has(call.status) && isCallOwnedByCurrentUser(call)) {
      nextActive = call;
    } else if (
      INCOMING_STATUSES.has(call.status) &&
      (call.direction === "inbound" || call.direction === "ai_handoff") &&
      !call.operator_user_id
    ) {
      nextIncoming.push(call);
    }
  }

  if (nextActive && !calls.some((c) => c.id === nextActive?.id && ACTIVE_STATUSES.has(c.status))) {
    cleanupWebRtc();
    nextActive = null;
  }

  setState({
    incomingCalls: nextIncoming,
    activeCall: nextActive,
    webrtcState: nextActive ? state.webrtcState : "idle",
  });
}

function upsertIncoming(call: ConversaCallItem) {
  if (call.operator_user_id && call.operator_user_id !== state.userId) {
    return;
  }
  const exists = state.incomingCalls.some((c) => c.id === call.id);
  const nextIncoming = exists
    ? state.incomingCalls.map((c) => (c.id === call.id ? call : c))
    : [call, ...state.incomingCalls];
  setState({ incomingCalls: nextIncoming });
}

function removeIncoming(callId: string) {
  const nextIncoming = state.incomingCalls.filter((c) => c.id !== callId);
  if (nextIncoming.length !== state.incomingCalls.length) {
    setState({ incomingCalls: nextIncoming });
  }
}

function handleSseEvent(eventType: string, rawData: string) {
  if (!rawData) return;
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return;
  }

  if (eventType === "call.snapshot") {
    const calls = (parsed as { calls?: ConversaCallItem[] })?.calls;
    if (Array.isArray(calls)) {
      applySnapshot(calls);
    }
    return;
  }

  const call = parsed as ConversaCallItem;
  if (!call || !call.id) return;

  if (eventType === "call.incoming" || eventType === "call.handoff_requested") {
    upsertIncoming(call);
    return;
  }

  if (eventType === "call.accepted") {
    removeIncoming(call.id);
    if (isCallOwnedByCurrentUser(call)) {
      setState({ activeCall: call });
    }
    return;
  }

  if (eventType === "call.updated") {
    if (state.activeCall?.id === call.id || isCallOwnedByCurrentUser(call)) {
      setState({ activeCall: call });
    } else if (INCOMING_STATUSES.has(call.status) && !call.operator_user_id) {
      upsertIncoming(call);
    }
    return;
  }

  if (eventType === "call.ended") {
    removeIncoming(call.id);
    if (state.activeCall?.id === call.id) {
      cleanupWebRtc();
      setState({ activeCall: null, webrtcState: "idle" });
    }
  }
}

function buildSseUrl(workspaceId: string): string {
  const isProd = Boolean(import.meta.env.PROD);
  const apiBase = isProd ? (import.meta.env.VITE_API_URL || "") : "";
  return `${apiBase}/api/v1/workspaces/${workspaceId}/conversa/events`;
}

function scheduleSseReconnect(workspaceId: string) {
  if (!state.enabled || state.workspaceId !== workspaceId || typeof window === "undefined") return;
  const delay = RECONNECT_DELAYS_MS[Math.min(sseAttempt, RECONNECT_DELAYS_MS.length - 1)];
  sseAttempt += 1;
  sseReconnectTimer = window.setTimeout(() => {
    if (typeof window === "undefined") return;
    void openSseStream(workspaceId);
  }, delay);
}

async function openSseStream(workspaceId: string) {
  stopSseLoop();
  if (!state.enabled || state.workspaceId !== workspaceId || typeof fetch !== "function") {
    return;
  }

  const controller = new AbortController();
  sseAbort = controller;
  const token =
    typeof localStorage !== "undefined"
      ? localStorage.getItem("softforge_access_token")
      : null;

  const headers: Record<string, string> = {
    Accept: "text/event-stream",
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  try {
    const response = await fetch(buildSseUrl(workspaceId), {
      method: "GET",
      headers,
      credentials: "include",
      signal: controller.signal,
    });
    if (!response.ok || !response.body || typeof response.body.getReader !== "function") {
      scheduleSseReconnect(workspaceId);
      return;
    }

    sseAttempt = 0;
    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let currentEvent = "message";
    let currentDataLines: string[] = [];

    while (!controller.signal.aborted) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";

      for (const rawLine of lines) {
        const line = rawLine.replace(/\r$/, "");
        if (line === "") {
          if (currentDataLines.length > 0) {
            handleSseEvent(currentEvent, currentDataLines.join("\n"));
          }
          currentEvent = "message";
          currentDataLines = [];
        } else if (line.startsWith(":")) {
          // heartbeat
        } else if (line.startsWith("event:")) {
          currentEvent = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          currentDataLines.push(line.slice(5).trimStart());
        }
      }
    }

    if (!controller.signal.aborted) {
      scheduleSseReconnect(workspaceId);
    }
  } catch {
    if (!controller.signal.aborted) {
      scheduleSseReconnect(workspaceId);
    }
  }
}

function extractApiError(err: unknown, fallback: string): string {
  const anyErr = err as {
    response?: { data?: { message?: string; detail?: string } };
    message?: string;
  };
  return (
    anyErr?.response?.data?.message ||
    anyErr?.response?.data?.detail ||
    anyErr?.message ||
    fallback
  );
}

export async function refreshVoiceEnabled(workspaceId: string): Promise<void> {
  const enabled = await checkWorkspaceVoiceCallsEnabled(workspaceId);
  if (state.workspaceId === workspaceId) {
    setState({ voiceEnabled: enabled });
  }
}

export function configureVoiceCallsSession(params: {
  workspaceId: string | null;
  userId: string | null;
  enabled: boolean;
}): void {
  const changed =
    state.workspaceId !== params.workspaceId ||
    state.userId !== params.userId ||
    state.enabled !== params.enabled;

  if (!changed) return;

  stopSseLoop();
  if (!params.enabled || !params.workspaceId) {
    cleanupWebRtc();
    setState({
      ...INITIAL_STATE,
      workspaceId: params.workspaceId,
      userId: params.userId,
      enabled: params.enabled,
    });
    return;
  }

  sseAttempt = 0;
  setState({
    workspaceId: params.workspaceId,
    userId: params.userId,
    enabled: true,
    incomingCalls: [],
    activeCall: null,
    errorMessage: null,
  });
  void refreshVoiceEnabled(params.workspaceId);
  void openSseStream(params.workspaceId);
}

export async function startOutboundCall(threadId: string): Promise<void> {
  if (!state.workspaceId) return;
  if (state.activeCall) {
    setState({
      errorMessage: "Você já está em uma chamada ativa. Encerre-a antes de discar novamente.",
    });
    return;
  }
  setState({ busyAction: "outbound", errorMessage: null, webrtcState: "connecting" });
  try {
    const rtc = await startWebRtcCallSession({
      onConnectionState: (connState) => {
        setState({ webrtcState: connState });
      },
    });
    webrtcSession = rtc;
    const res = await startOutboundVoiceCall(state.workspaceId, {
      thread_id: threadId,
      sdp_offer: rtc.sdpOffer,
    });
    if (res.sdp_answer) {
      await rtc.applyAnswer(res.sdp_answer);
    }
    setState({ activeCall: res.call, busyAction: null });
  } catch (err) {
    cleanupWebRtc();
    setState({
      busyAction: null,
      webrtcState: "idle",
      errorMessage: extractApiError(err, "Não foi possível iniciar a chamada de voz."),
    });
  }
}

export async function acceptIncomingCall(call: ConversaCallItem): Promise<void> {
  if (!state.workspaceId) return;
  if (state.activeCall) {
    setState({
      errorMessage: "Você já está em uma chamada ativa. Outro operador livre pode atender.",
    });
    return;
  }
  setState({ busyAction: "accept", errorMessage: null, webrtcState: "connecting" });
  try {
    // Lição #2 DeskVoice: negociar SDP (Full ICE) antes de enviar accept ao backend/gateway
    const rtc = await startWebRtcCallSession({
      onConnectionState: (connState) => {
        setState({ webrtcState: connState });
      },
    });
    webrtcSession = rtc;
    const res = await acceptVoiceCall(state.workspaceId, call.id, rtc.sdpOffer);
    if (res.sdp_answer) {
      await rtc.applyAnswer(res.sdp_answer);
    }
    setState({
      activeCall: res.call,
      incomingCalls: state.incomingCalls.filter((c) => c.id !== call.id),
      busyAction: null,
    });
  } catch (err) {
    cleanupWebRtc();
    setState({
      busyAction: null,
      webrtcState: "idle",
      errorMessage: extractApiError(err, "Não foi possível atender a chamada."),
    });
  }
}

export async function rejectIncomingCall(callId: string): Promise<void> {
  if (!state.workspaceId) return;
  setState({ busyAction: "reject", errorMessage: null });
  try {
    await rejectVoiceCall(state.workspaceId, callId, "declined");
  } catch (err) {
    setState({
      errorMessage: extractApiError(err, "Falha ao recusar chamada."),
    });
  } finally {
    setState({
      busyAction: null,
      incomingCalls: state.incomingCalls.filter((c) => c.id !== callId),
    });
  }
}

export async function endActiveCall(): Promise<void> {
  if (!state.workspaceId || !state.activeCall) return;
  const callId = state.activeCall.id;
  setState({ busyAction: "end", errorMessage: null });
  try {
    await endVoiceCall(state.workspaceId, callId, "user_ended");
  } catch (err) {
    setState({
      errorMessage: extractApiError(err, "Aviso ao encerrar chamada no servidor."),
    });
  } finally {
    cleanupWebRtc();
    setState({ activeCall: null, busyAction: null, webrtcState: "idle" });
  }
}

export async function toggleActiveCallMute(): Promise<void> {
  if (!state.workspaceId || !state.activeCall) return;
  const nextMuted = !state.activeCall.muted;
  setState({ busyAction: "mute" });
  webrtcSession?.setMuted(nextMuted);
  try {
    const updated = await muteVoiceCall(state.workspaceId, state.activeCall.id, nextMuted);
    setState({ activeCall: updated, busyAction: null });
  } catch {
    setState({
      activeCall: { ...state.activeCall, muted: nextMuted },
      busyAction: null,
    });
  }
}

export function silenceRingtone(): void {
  setState({ ringtoneMuted: !state.ringtoneMuted });
}

export function clearVoiceError(): void {
  setState({ errorMessage: null });
}

export function getVoiceCallsSnapshot(): VoiceCallsState {
  return state;
}

export function subscribeVoiceCalls(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useVoiceCallsState(): VoiceCallsState {
  return useSyncExternalStore(
    subscribeVoiceCalls,
    getVoiceCallsSnapshot,
    getVoiceCallsSnapshot
  );
}

export function resetVoiceCallsStore(): void {
  stopSseLoop();
  cleanupWebRtc();
  if (ringtone) {
    ringtone.stop();
    ringtone = null;
  }
  sseAttempt = 0;
  state = { ...INITIAL_STATE };
  emit();
}

export function dispatchVoiceCallSseEventForTest(
  eventType: string,
  data: unknown
): void {
  handleSseEvent(eventType, JSON.stringify(data));
}
