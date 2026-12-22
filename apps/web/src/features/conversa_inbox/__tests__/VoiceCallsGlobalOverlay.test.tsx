import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversaCallItem } from "../conversaCallsApi";
import { PreCallPopover } from "../components/PreCallPopover";
import { VoiceCallsGlobalOverlay } from "../components/VoiceCallsGlobalOverlay";
import {
  dispatchVoiceCallSseEventForTest,
  resetVoiceCallsStore,
  setVoiceWebRtcStateForTest,
} from "../voice/voiceCallsStore";
import { WhatsAppInstanceSettingsModal } from "@/features/whatsapp/components/WhatsAppInstanceSettingsModal";

const mockNavigate = vi.fn();
const mockAxiosGet = vi.fn();
const mockAxiosPost = vi.fn();
const mockAxiosPatch = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: unknown[]) => mockAxiosGet(...args),
    post: (...args: unknown[]) => mockAxiosPost(...args),
    patch: (...args: unknown[]) => mockAxiosPatch(...args),
  },
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    navigate: mockNavigate,
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: { id: "ws-1", name: "SoftForge", role: "member" },
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-op-1", email: "op1@softforge.com", full_name: "Operador 1" },
  }),
}));

function makeCall(overrides: Partial<ConversaCallItem> = {}): ConversaCallItem {
  return {
    id: "call-1",
    workspace_id: "ws-1",
    thread_id: "thread-1",
    contact_id: "contact-1",
    operator_user_id: null,
    direction: "inbound",
    status: "ringing",
    peer_phone: "5511999991111",
    contact_name: "Maria Cliente",
    muted: false,
    duration_seconds: 0,
    started_at: new Date().toISOString(),
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("VoiceCallsGlobalOverlay, PreCallPopover & WhatsAppInstanceSettingsModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetVoiceCallsStore();
    mockAxiosGet.mockResolvedValue({ data: [] });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, body: null })
    );
  });

  it("exibe pop-up de chamada entrante, navega para /crm/inbox?thread=id e fecha quando outro operador atende", async () => {
    render(<VoiceCallsGlobalOverlay />);

    act(() => {
      dispatchVoiceCallSseEventForTest("call.incoming", makeCall());
    });

    expect(screen.getByTestId("incoming-voice-call-popup")).toBeInTheDocument();
    expect(screen.getByText("Maria Cliente")).toBeInTheDocument();
    expect(screen.getByText("Chamada de voz recebida")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Abrir conversa" }));
    expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=thread-1");

    act(() => {
      dispatchVoiceCallSseEventForTest(
        "call.accepted",
        makeCall({ status: "connecting", operator_user_id: "user-op-2" })
      );
    });

    expect(screen.queryByTestId("incoming-voice-call-popup")).not.toBeInTheDocument();
  });

  it("exibe motivo da IA em handoff assistido, controles do Dock, rota /crm/inbox?thread=id e botão Reconectar áudio", async () => {
    mockAxiosPost.mockResolvedValueOnce({
      data: makeCall({ id: "call-active", status: "active", operator_user_id: "user-op-1", muted: true }),
    });
    mockAxiosPost.mockResolvedValueOnce({
      data: makeCall({ id: "call-active", status: "ended", operator_user_id: "user-op-1" }),
    });

    render(<VoiceCallsGlobalOverlay />);

    // Coloca operador em chamada ativa
    act(() => {
      dispatchVoiceCallSseEventForTest(
        "call.accepted",
        makeCall({
          id: "call-active",
          status: "active",
          operator_user_id: "user-op-1",
          contact_name: "João Ativo",
        })
      );
    });

    expect(screen.getByTestId("active-voice-call-dock")).toBeInTheDocument();
    expect(screen.getByText("João Ativo")).toBeInTheDocument();
    expect(screen.getByLabelText("Níveis de áudio")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Conversa" }));
    expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=thread-1");

    // Quando WebRTC degrada, exibe botão manual Reconectar áudio
    act(() => {
      setVoiceWebRtcStateForTest("disconnected");
    });
    expect(screen.getByTestId("dock-reconnect-audio-button")).toBeInTheDocument();
    expect(screen.getByText("Áudio desconectado")).toBeInTheDocument();

    // Chega handoff da IA enquanto operador já está ocupado
    act(() => {
      dispatchVoiceCallSseEventForTest(
        "call.handoff_requested",
        makeCall({
          id: "call-handoff",
          direction: "ai_handoff",
          status: "handoff_pending",
          contact_name: "Ana IA",
          ai_reason: "Dúvida técnica sobre proposta",
        })
      );
    });

    expect(screen.getByText("Solicitada pela IA")).toBeInTheDocument();
    expect(screen.getByText(/Dúvida técnica sobre proposta/)).toBeInTheDocument();
    expect(screen.getByText(/Em chamada — outro operador livre pode atender/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Iniciar ligação/i })).toBeDisabled();

    // Mudo e Encerrar no dock
    fireEvent.click(screen.getByRole("button", { name: /Silenciar microfone/i }));
    await waitFor(() => {
      expect(mockAxiosPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/conversa/calls/call-active/mute",
        { muted: true }
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Encerrar/i }));
    await waitFor(() => {
      expect(mockAxiosPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-1/conversa/calls/call-active/end",
        { reason: "user_ended" }
      );
    });
    expect(screen.queryByTestId("active-voice-call-dock")).not.toBeInTheDocument();
  });

  it("PreCallPopover exibe diagnóstico saudável, instância pronta e alerta com atalho quando voz está desativada", async () => {
    const onOpenChange = vi.fn();
    const onNavigateToWhatsAppSettings = vi.fn();

    mockAxiosGet.mockResolvedValueOnce({
      data: {
        gateway_reachable: true,
        webrtc_udp_port: 34790,
        webrtc_public_ips: ["212.56.43.46"],
        stun_urls: ["stun:stun.l.google.com:19302"],
        udp_configured: true,
        public_ip_configured: true,
        voice_ready: true,
        instances: [
          {
            instance_id: "inst-ready",
            name: "Comercial Principal",
            phone_number: "5511999990001",
            status: "connected",
            enable_voice_calls: true,
            reject_calls: false,
            gateway_connected: true,
            gateway_voice_enabled: true,
            ready: true,
          },
        ],
        warnings: [],
      },
    });

    const { rerender } = render(
      <PreCallPopover
        open={true}
        onOpenChange={onOpenChange}
        workspaceId="ws-1"
        threadId="thread-1"
        contactName="Cliente Teste"
        contactPhone="5511999991234"
        onNavigateToWhatsAppSettings={onNavigateToWhatsAppSettings}
      />
    );

    await waitFor(() => {
      expect(screen.getByText(/Pronto para ligar · UDP 34790/)).toBeInTheDocument();
    });
    expect(screen.getByTestId("pre-call-start-button")).toBeEnabled();
    expect(screen.getByLabelText("Instância WhatsApp")).toHaveValue("inst-ready");

    // Reabre simulando voz desabilitada: exibe alerta + atalho Configurar WhatsApp
    mockAxiosGet.mockResolvedValueOnce({
      data: {
        gateway_reachable: true,
        webrtc_udp_port: 34790,
        webrtc_public_ips: ["212.56.43.46"],
        stun_urls: [],
        udp_configured: true,
        public_ip_configured: true,
        voice_ready: false,
        instances: [
          {
            instance_id: "inst-off",
            name: "Suporte",
            phone_number: "5511999990002",
            status: "connected",
            enable_voice_calls: false,
            reject_calls: false,
            gateway_connected: true,
            gateway_voice_enabled: false,
            ready: false,
          },
        ],
        warnings: ["Nenhuma instância conectada está com 'Chamadas de voz 1:1' habilitado."],
      },
    });

    rerender(
      <PreCallPopover
        open={false}
        onOpenChange={onOpenChange}
        workspaceId="ws-1"
        threadId="thread-1"
        contactName="Cliente Teste"
        contactPhone="5511999991234"
        onNavigateToWhatsAppSettings={onNavigateToWhatsAppSettings}
      />
    );
    rerender(
      <PreCallPopover
        open={true}
        onOpenChange={onOpenChange}
        workspaceId="ws-1"
        threadId="thread-1"
        contactName="Cliente Teste"
        contactPhone="5511999991234"
        onNavigateToWhatsAppSettings={onNavigateToWhatsAppSettings}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("pre-call-start-button")).toBeDisabled();
    });
    const shortcutBtn = screen.getByRole("button", { name: /Configurar WhatsApp/i });
    fireEvent.click(shortcutBtn);
    expect(onNavigateToWhatsAppSettings).toHaveBeenCalledTimes(1);
  });

  it("aplica exclusividade mútua entre enable_voice_calls e reject_calls com aviso operacional", () => {
    render(
      <WhatsAppInstanceSettingsModal
        open={true}
        workspaceId="ws-1"
        instance={{
          id: "inst-1",
          workspace_id: "ws-1",
          name: "WhatsApp Principal",
          phone_number: "5511999990001",
          status: "connected",
          qr_code: null,
          is_active: true,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
          settings: {
            read_receipt_mode: "on_view",
            view_read_delay_seconds: 3,
            auto_read_delay_seconds: 5,
            reject_calls: true,
            reject_calls_message: "Recusada",
            enable_voice_calls: false,
            auto_view_status: false,
            always_online: false,
            sync_phone_read: true,
            ignore_groups: false,
          },
        }}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />
    );

    const rejectSwitch = screen.getByRole("switch", {
      name: "Recusar chamadas de voz e vídeo automaticamente",
    });
    const voiceSwitch = screen.getByRole("switch", {
      name: "Habilitar chamadas de voz 1:1 no App Conversas (WebRTC)",
    });

    expect(rejectSwitch).toBeChecked();
    expect(voiceSwitch).not.toBeChecked();

    // Ligar Voz 1:1 desliga Recusar automaticamente e exibe aviso operacional
    fireEvent.click(voiceSwitch);
    expect(voiceSwitch).toBeChecked();
    expect(rejectSwitch).not.toBeChecked();
    expect(screen.getByText(/2 outros aparelhos vinculados/)).toBeInTheDocument();

    // Religar Recusar desliga Voz 1:1 e oculta aviso
    fireEvent.click(rejectSwitch);
    expect(rejectSwitch).toBeChecked();
    expect(voiceSwitch).not.toBeChecked();
    expect(screen.queryByText(/2 outros aparelhos vinculados/)).not.toBeInTheDocument();
  });
});
