export type WhatsAppReadReceiptMode =
  | "on_view"
  | "auto_delay"
  | "on_reply_or_close"
  | "never_on_phone";

export interface WhatsAppInstanceSettings {
  read_receipt_mode: WhatsAppReadReceiptMode;
  view_read_delay_seconds: number;
  auto_read_delay_seconds: number;
  reject_calls: boolean;
  reject_calls_message: string;
  enable_voice_calls?: boolean;
  auto_view_status: boolean;
  always_online: boolean;
  sync_phone_read: boolean;
  ignore_groups: boolean;
}

export interface WhatsAppInstance {
  id: string;
  workspace_id: string;
  name: string;
  phone_number: string | null;
  jid?: string | null;
  status: "disconnected" | "connecting" | "qr_ready" | "connected" | "error";
  qr_code: string | null;
  api_key_prefix?: string | null;
  api_key?: string | null;
  webhooks_count?: number;
  enable_storage_vault?: boolean;
  enable_conversa?: boolean;
  enable_external_api?: boolean;
  enable_agentic?: boolean;
  settings?: WhatsAppInstanceSettings;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppInstanceWebhook {
  id: string;
  workspace_id: string;
  instance_id: string;
  name: string;
  url: string;
  secret: string;
  subscribed_events: string[];
  is_active: boolean;
  last_status_code: number | null;
  last_triggered_at: string | null;
  failure_count: number;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppWebhookDelivery {
  id: string;
  subscription_id: string;
  instance_id: string;
  event_type: string;
  status: string;
  attempt: number;
  response_status_code: number | null;
  response_excerpt: string | null;
  error_message: string | null;
  delivered_at: string | null;
  created_at: string;
}

export interface WhatsAppQRCodeResponse {
  instance_id: string;
  status: string;
  qr_code: string | null;
  qr_base64: string | null;
}

export interface WhatsAppStatusResponse {
  instance_id: string;
  status: string;
  connected?: boolean;
  logged_in?: boolean;
  phone: string | null;
  jid?: string | null;
  name?: string | null;
}

export interface WhatsAppMessage {
  id: string;
  workspace_id: string;
  instance_id: string;
  conversation_id?: string | null;
  conversation_code?: string | null;
  external_id?: string | null;
  direction: "inbound" | "outbound";
  to_phone: string;
  from_phone: string;
  content: string;
  media_type?: "text" | "image" | "video" | "audio" | "document" | "sticker" | null;
  media_url?: string | null;
  media_filename?: string | null;
  media_mimetype?: string | null;
  media_size_bytes?: number | null;
  caption?: string | null;
  quoted_message_id?: string | null;
  quoted_text?: string | null;
  mentioned_jids?: string[];
  reactions_json?: Record<string, string>;
  is_edited?: boolean;
  is_revoked?: boolean;
  status: "pending" | "sent" | "delivered" | "read" | "played" | "revoked" | "failed";
  error_message: string | null;
  created_at: string;
}

export interface WhatsAppConversation {
  id: string;
  workspace_id: string;
  instance_id: string;
  contact_phone: string;
  contact_name: string | null;
  code: string;
  status: string;
  last_message: WhatsAppMessage | null;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppMediaSendRequest {
  to_phone: string;
  media_type: "image" | "video" | "audio" | "document" | "sticker";
  media_data?: string;
  stored_file_id?: string;
  stored_file_code?: string;
  filename?: string;
  caption?: string;
  is_voice_note?: boolean;
}

export interface ConversationSummary {
  phone: string;
  lastMessage: WhatsAppMessage;
  unreadCount?: number;
  conversation?: WhatsAppConversation;
}
