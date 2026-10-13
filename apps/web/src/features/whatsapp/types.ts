export interface WhatsAppInstance {
  id: string;
  workspace_id: string;
  name: string;
  phone_number: string | null;
  status: "disconnected" | "connecting" | "qr_ready" | "connected" | "error";
  qr_code: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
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
  phone: string | null;
}

export interface WhatsAppMessage {
  id: string;
  workspace_id: string;
  instance_id: string;
  conversation_id?: string | null;
  conversation_code?: string | null;
  direction: "inbound" | "outbound";
  to_phone: string;
  from_phone: string;
  content: string;
  media_type?: "text" | "image" | "video" | "audio" | "document" | null;
  media_url?: string | null;
  media_filename?: string | null;
  media_mimetype?: string | null;
  media_size_bytes?: number | null;
  caption?: string | null;
  status: "pending" | "sent" | "delivered" | "read" | "failed";
  error_message: string | null;
  created_at: string;
}

export interface WhatsAppConversation {
  id: string;
  workspace_id: string;
  instance_id: string;
  contact_phone: string;
  contact_name: string | null;
  code: string; // ex: "#A8F2"
  status: string;
  last_message: WhatsAppMessage | null;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppMediaSendRequest {
  to_phone: string;
  media_type: "image" | "video" | "audio" | "document";
  media_data: string;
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

