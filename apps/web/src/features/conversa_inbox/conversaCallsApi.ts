import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface ConversaCallTelemetry {
  rx_packets?: number;
  tx_packets?: number;
  rx_nonzero_samples?: number;
  tx_nonzero_samples?: number;
  connected_ms?: number;
  [key: string]: unknown;
}

export type ConversaCallDirection = "inbound" | "outbound" | "ai_handoff";

export type ConversaCallStatus =
  | "ringing"
  | "handoff_pending"
  | "connecting"
  | "active"
  | "reconnecting"
  | "ended"
  | "rejected"
  | "missed"
  | "failed";

export interface ConversaCallItem {
  id: string;
  workspace_id: string;
  instance_id?: string | null;
  thread_id?: string | null;
  contact_id?: string | null;
  operator_user_id?: string | null;
  ai_offer_id?: string | null;
  whatsapp_call_id?: string | null;
  direction: ConversaCallDirection | string;
  status: ConversaCallStatus | string;
  peer_jid?: string | null;
  peer_phone?: string | null;
  peer_name?: string | null;
  contact_name?: string | null;
  contact_avatar_url?: string | null;
  thread_code?: string | null;
  ai_reason?: string | null;
  ai_summary?: string | null;
  muted: boolean;
  end_reason?: string | null;
  duration_seconds: number;
  telemetry?: ConversaCallTelemetry;
  started_at: string;
  answered_at?: string | null;
  ended_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversaCallActionResponse {
  call: ConversaCallItem;
  sdp_answer?: string | null;
}

export async function listVoiceCalls(
  workspaceId: string,
  activeOnly = false
): Promise<ConversaCallItem[]> {
  const { data } = await AXIOS_INSTANCE.get<ConversaCallItem[]>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls`,
    { params: { active_only: activeOnly } }
  );
  return Array.isArray(data) ? data : [];
}

export async function startOutboundVoiceCall(
  workspaceId: string,
  payload: {
    thread_id: string;
    sdp_offer?: string | null;
    instance_id?: string | null;
  }
): Promise<ConversaCallActionResponse> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallActionResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/outbound`,
    payload
  );
  return data;
}

export async function acceptVoiceCall(
  workspaceId: string,
  callId: string,
  sdpOffer?: string | null
): Promise<ConversaCallActionResponse> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallActionResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/${callId}/accept`,
    sdpOffer ? { sdp_offer: sdpOffer } : {}
  );
  return data;
}

export async function rejectVoiceCall(
  workspaceId: string,
  callId: string,
  reason = "declined"
): Promise<ConversaCallItem> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallItem>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/${callId}/reject`,
    { reason }
  );
  return data;
}

export async function endVoiceCall(
  workspaceId: string,
  callId: string,
  reason = "user_ended"
): Promise<ConversaCallItem> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallItem>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/${callId}/end`,
    { reason }
  );
  return data;
}

export async function exchangeVoiceCallSdp(
  workspaceId: string,
  callId: string,
  sdpOffer: string
): Promise<ConversaCallActionResponse> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallActionResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/${callId}/sdp`,
    { sdp_offer: sdpOffer }
  );
  return data;
}

export async function muteVoiceCall(
  workspaceId: string,
  callId: string,
  muted: boolean
): Promise<ConversaCallItem> {
  const { data } = await AXIOS_INSTANCE.post<ConversaCallItem>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/${callId}/mute`,
    { muted }
  );
  return data;
}

interface WhatsAppInstanceLite {
  status?: string;
  settings?: {
    enable_voice_calls?: boolean;
    reject_calls?: boolean;
  };
}

export interface ConversaCallInstanceDiagnostic {
  instance_id: string;
  name: string;
  phone_number?: string | null;
  status: string;
  enable_voice_calls: boolean;
  reject_calls: boolean;
  gateway_connected: boolean;
  gateway_voice_enabled: boolean;
  ready: boolean;
}

export interface ConversaCallDiagnosticsResponse {
  gateway_reachable: boolean;
  webrtc_udp_port: number;
  webrtc_public_ips: string[];
  stun_urls: string[];
  udp_configured: boolean;
  public_ip_configured: boolean;
  voice_ready: boolean;
  instances: ConversaCallInstanceDiagnostic[];
  warnings: string[];
}

export async function getVoiceCallsDiagnostics(
  workspaceId: string
): Promise<ConversaCallDiagnosticsResponse> {
  const { data } = await AXIOS_INSTANCE.get<ConversaCallDiagnosticsResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/calls/diagnostics`
  );
  return data;
}

export async function checkWorkspaceVoiceCallsEnabled(
  workspaceId: string
): Promise<boolean> {
  try {
    const { data } = await AXIOS_INSTANCE.get<WhatsAppInstanceLite[]>(
      `/api/v1/workspaces/${workspaceId}/whatsapp/instances`
    );
    if (!Array.isArray(data)) return false;
    return data.some(
      (inst) =>
        inst.status === "connected" &&
        Boolean(inst.settings?.enable_voice_calls) &&
        !inst.settings?.reject_calls
    );
  } catch {
    return false;
  }
}
