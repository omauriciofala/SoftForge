import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { writeSessionAppTabs } from "@/core/router";
import {
  getFeatureBasePath,
  getRegisteredFeatures,
  resolveFeatureBySlug,
} from "@/features/registry";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { WhatsAppApiHubModal } from "@/features/whatsapp/components/WhatsAppApiHubModal";
import { WhatsAppInstancesTab } from "@/features/whatsapp/components/WhatsAppInstancesTab";
import { AXIOS_INSTANCE } from "@/lib/api-client";

let currentMockRole: "owner" | "member" = "member";
const mockNavigate = vi.fn();

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: {
      id: "ws-omni-1",
      name: "Workspace OmniChannel",
      slug: "ws-omni",
      owner_id: "u-owner",
      role: currentMockRole,
      created_at: "2026-11-17T00:00:00Z",
    },
    workspaces: [],
  }),
}));

vi.mock("@/core/router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/router")>();
  return {
    ...actual,
    useRouter: () => ({
      pathname: "/crm/wpp/whatsapp",
      search: "",
      hash: "",
      segments: ["crm", "wpp", "whatsapp"],
      navigate: mockNavigate,
    }),
  };
});

describe("ADR-0010: Motor OmniChannel WhatsApp (/crm/wpp), 3 Objetivos e Acervo Protegido", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    currentMockRole = "member";
  });

  it("posiciona Canais (com subsidebar) no final do App Conversa em /crm/wpp redirecionando /canais/* e /crm/canais/*", () => {
    const features = getRegisteredFeatures();
    const canais = resolveFeatureBySlug("wpp", features, "conversa");
    const byGlobalCanais = resolveFeatureBySlug("canais", features);
    const byCrmCanais = resolveFeatureBySlug("canais", features, "conversa");

    expect(canais).toBeDefined();
    expect(canais?.appId).toBe("conversa");
    expect(canais?.slug).toBe("wpp");
    expect(canais?.label).toBe("Canais");
    expect(canais?.order).toBe(90);
    expect(canais?.subNav?.[0]?.items.map((i) => i.id)).toEqual([
      "instancias",
      "whatsapp",
      "instagram",
      "messenger",
      "gbp",
      "templates",
    ]);
    expect(getFeatureBasePath(canais!)).toBe("/crm/wpp");
    expect(byGlobalCanais?.id).toBe("whatsapp");
    expect(byCrmCanais?.id).toBe("whatsapp");

    // Garante que não ficou item duplicado no Core
    expect(features.some((f) => f.appId === "core" && f.id === "whatsapp")).toBe(false);

    const normalized = writeSessionAppTabs(
      [
        { app_id: "core", last_path: "/canais/whatsapp" },
        { app_id: "conversa", last_path: "/crm/canais/whatsapp" },
      ],
      false
    );
    expect(normalized).toEqual([
      { app_id: "core", last_path: "/hooks" },
      { app_id: "conversa", last_path: "/crm/wpp/whatsapp" },
    ]);
  });

  it("renderiza 1 linha enxuta na Grid por instância (ARQ Sempre + 3 switches compactos + Kebab) e divide WhatsAppApiHubModal em 3 abas técnicas", async () => {
    const user = userEvent.setup();
    const onRefresh = vi.fn();
    const onOpenApiHub = vi.fn();
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} });
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] });

    const sampleInstance = {
      id: "inst-vault-only",
      workspace_id: "ws-omni-1",
      name: "M&M Representações",
      phone_number: "559990107004",
      status: "connected" as const,
      qr_code: null,
      api_key: "wpp_live_abcd1234567890",
      api_key_prefix: "wpp_live_abcd",
      webhooks_count: 2,
      enable_storage_vault: true,
      enable_conversa: false,
      enable_external_api: true,
      enable_agentic: false,
      is_active: true,
      created_at: "2026-11-17T12:00:00Z",
      updated_at: "2026-11-17T12:00:00Z",
    };

    render(
      <>
        <WhatsAppInstancesTab
          workspaceId="ws-omni-1"
          loading={false}
          onRefresh={onRefresh}
          onConnect={vi.fn()}
          onOpenChat={vi.fn()}
          onOpenApiHub={onOpenApiHub}
          instances={[sampleInstance]}
        />
        <WhatsAppApiHubModal
          open={true}
          workspaceId="ws-omni-1"
          instance={sampleInstance}
          onClose={vi.fn()}
          onUpdated={onRefresh}
        />
      </>
    );

    expect(screen.getByText("ARQ Sempre")).toBeInTheDocument();
    // Garante que o seletor de colunas (<ColumnSelector />) pareou via tableKey com DataTableCard
    expect(screen.getByRole("button", { name: /Colunas/i })).toBeInTheDocument();
    // Instância conectada não exibe botão rápido 'QR Code' fora do Kebab
    expect(screen.queryByRole("button", { name: /^QR Code$/i })).not.toBeInTheDocument();

    // Clicar em '2 assinante(s)' abre direto na aba Webhooks
    await user.click(screen.getByRole("button", { name: /2 assinante\(s\)/i }));
    expect(onOpenApiHub).toHaveBeenCalledWith(sampleInstance, "webhooks");

    const agenticSwitch = screen.getByRole("switch", {
      name: /Agêntico pelo WhatsApp em M&M Representações/i,
    });
    await user.click(agenticSwitch);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-omni-1/whatsapp/instances/inst-vault-only",
        { enable_agentic: true }
      );
      expect(onRefresh).toHaveBeenCalled();
    });

    // Valida as 3 abas técnicas no Modal API Hub & Webhooks
    expect(screen.getByRole("tab", { name: /1\. Credenciais/i })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(screen.getByText(/Credenciais Dedicadas da Instância/i)).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /2\. Webhooks & Logs/i }));
    expect(
      screen.getByPlaceholderText(/https:\/\/sistema\.redepronta\.com/i)
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("tab", { name: /3\. Repositório de Mídias & cURL/i })
    );
    expect(
      screen.getByText(/Repositório Único de Mídias na API/i)
    ).toBeInTheDocument();
  });

  it("exibe Trava de Acervo Protegido para operadores comuns e permite vínculo OmniChannel Zero-Cópia", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: { persons: [] } });
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "file-1",
        code: "0042",
        uploaded_by_user_id: "u-owner",
        scope: "module",
        filename: "foto_obra.jpg",
        content_type: "image/jpeg",
        file_size_bytes: 4096,
        storage_backend: "local",
        is_public: false,
        tags: [],
        is_protected_vault: true,
        module_links: [
          {
            id: "ml-1",
            file_id: "file-1",
            module_key: "tickets",
            module_label: "Tickets",
            context_group: "chamados",
            context_group_label: "Chamados",
            context_id: "TKT-900",
            context_label: "Vazamento Hidráulico",
            target_route: "/tkt/chamados",
          },
        ],
        metadata_json: {},
        download_url: "/api/v1/workspaces/ws-omni-1/storage/files/file-1/download",
        created_at: "2026-11-17T12:00:00Z",
      },
    });

    render(
      <AttachmentModal
        open={true}
        onClose={vi.fn()}
        workspaceId="ws-omni-1"
        initialFile={{
          id: "file-1",
          code: "0042",
          uploaded_by_user_id: "u-owner",
          scope: "module",
          filename: "foto_obra.jpg",
          content_type: "image/jpeg",
          file_size_bytes: 4096,
          storage_backend: "local",
          is_public: false,
          tags: [],
          is_protected_vault: true,
          module_links: [],
          metadata_json: {},
          download_url: "/api/v1/workspaces/ws-omni-1/storage/files/file-1/download",
          created_at: "2026-11-17T12:00:00Z",
        }}
      />
    );

    expect(screen.getByText(/Acervo Protegido OmniChannel/i)).toBeInTheDocument();
    const protectedBtn = screen.getByRole("button", { name: /Protegido/i });
    expect(protectedBtn).toBeDisabled();

    const idInput = screen.getByPlaceholderText(/Código\/ID/i);
    await user.type(idInput, "TKT-900");
    await user.click(screen.getByRole("button", { name: /^Vincular$/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-omni-1/storage/files/file-1/module-links",
        expect.objectContaining({
          context_id: "TKT-900",
        })
      );
      expect(screen.getByText(/Vazamento Hidráulico/i)).toBeInTheDocument();
    });
  });

  it("exibe o avatar da conexão na grid e salva ajustes de leitura, chamadas, status e presença no modal Configurar Conexão", async () => {
    const user = userEvent.setup();
    const onRefresh = vi.fn();
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} });

    const { container } = render(
      <WhatsAppInstancesTab
        workspaceId="ws-omni-1"
        loading={false}
        onRefresh={onRefresh}
        onConnect={vi.fn()}
        onOpenChat={vi.fn()}
        onOpenApiHub={vi.fn()}
        instances={[
          {
            id: "inst-cfg-1",
            workspace_id: "ws-omni-1",
            name: "M&M Principal",
            phone_number: "559491234567",
            jid: "559491234567:14@s.whatsapp.net",
            status: "connected",
            qr_code: null,
            webhooks_count: 1,
            enable_conversa: true,
            enable_external_api: true,
            enable_agentic: false,
            settings: {
              read_receipt_mode: "on_view",
              view_read_delay_seconds: 3,
              auto_read_delay_seconds: 5,
              reject_calls: false,
              reject_calls_message: "Não atendemos chamadas aqui.",
              auto_view_status: false,
              always_online: false,
              sync_phone_read: true,
              ignore_groups: false,
            },
            is_active: true,
            created_at: "2026-11-18T12:00:00Z",
            updated_at: "2026-11-18T12:00:00Z",
          },
        ]}
      />
    );

    const avatarImg = container.querySelector('img[alt="M&M Principal"]');
    expect(avatarImg).not.toBeNull();
    expect(avatarImg?.getAttribute("src")).toContain(
      "/api/v1/whatsapp/avatars/ws-omni-1?target=559491234567&instance_id=inst-cfg-1"
    );

    await user.click(
      screen.getByRole("button", { name: /Configurar conexão M&M Principal/i })
    );

    expect(await screen.findByText("Configurar Conexão WhatsApp")).toBeInTheDocument();

    await user.click(
      screen.getByRole("switch", { name: /Recusar chamadas de voz e vídeo automaticamente/i })
    );
    await user.click(
      screen.getByRole("switch", { name: /Visualizar Status dos contatos automaticamente/i })
    );
    await user.click(screen.getByRole("switch", { name: /Sempre Online 24h/i }));

    await user.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-omni-1/whatsapp/instances/inst-cfg-1",
        expect.objectContaining({
          name: "M&M Principal",
          settings: expect.objectContaining({
            read_receipt_mode: "on_view",
            view_read_delay_seconds: 3,
            reject_calls: true,
            auto_view_status: true,
            always_online: true,
            sync_phone_read: true,
          }),
        })
      );
      expect(onRefresh).toHaveBeenCalled();
    });
  });
});
