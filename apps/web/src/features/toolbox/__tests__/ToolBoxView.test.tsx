import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getFeatureBasePath,
  getRegisteredFeatures,
  parseAppRouteSegments,
  resolveFeatureBySlug,
} from "@/features/registry";
import { BrasilApiView } from "@/features/brasilapi/BrasilApiView";
import { ToolBoxView } from "../ToolBoxView";
import { toolboxApi } from "../toolboxApi";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();
const mockPatch = vi.fn();
const mockDelete = vi.fn();
const mockNavigate = vi.fn();

let mockSegments: string[] = ["tools", "importar-emails"];
let mockSearch = "";

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
    put: (...args: unknown[]) => mockPut(...args),
    patch: (...args: unknown[]) => mockPatch(...args),
    delete: (...args: unknown[]) => mockDelete(...args),
  },
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: `/${mockSegments.join("/")}`,
    search: mockSearch,
    segments: mockSegments,
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => {
  const ws = {
    id: "ws-tb-1",
    name: "Workspace ToolBox",
    slug: "ws-tb",
    owner_id: "u-1",
    role: "owner" as const,
    created_at: "2026-12-11T00:00:00Z",
  };
  return {
    useWorkspaces: () => ({
      activeWorkspace: ws,
      workspaces: [ws],
    }),
    useOptionalWorkspaces: () => ({
      activeWorkspace: ws,
      workspaces: [ws],
    }),
  };
});

function renderToolBox() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ToolBoxView />
    </QueryClientProvider>
  );
}

describe("ToolBox — Rotas /api/v1, Resiliência e Telas", () => {
  beforeEach(() => {
    mockSegments = ["tools", "importar-emails"];
    mockSearch = "";
    if (typeof window !== "undefined") {
      window.history.replaceState({}, "", "/");
    }
    mockGet.mockReset();
    mockPost.mockReset();
    mockPut.mockReset();
    mockPatch.mockReset();
    mockDelete.mockReset();
    mockNavigate.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it("todos os 40 métodos de toolboxApi usam o prefixo /api/v1/workspaces/{wsId}/toolbox/", async () => {
    mockGet.mockResolvedValue({ data: {} });
    mockPost.mockResolvedValue({ data: {} });
    mockPut.mockResolvedValue({ data: {} });
    mockDelete.mockResolvedValue({ data: {} });

    const wsId = "ws-tb-1";
    const connId = "conn-1";
    const jobId = "job-1";
    const caOptions = {
      import_pessoas: true,
      import_accounts: true,
      import_categories: true,
      import_cost_centers: true,
      import_payables: true,
      import_receivables: true,
      period_mode: "last_year" as const,
      status_filter: "all" as const,
      conflict_mode: "create_only" as const,
      reconcile_balances: true,
    };

    await toolboxApi.getGoogleOAuthConfig(wsId);
    await toolboxApi.updateGoogleOAuthConfig(wsId, {
      client_id: "cid",
      client_secret: "sec",
      is_enabled: true,
    });
    await toolboxApi.revealGoogleOAuthSecret(wsId);
    await toolboxApi.authorizeGoogleOAuth(wsId, { return_path: "/tools/importar-emails" });
    await toolboxApi.listConnections(wsId);
    await toolboxApi.createImapConnection(wsId, {
      name: "IMAP",
      provider: "imap",
      source_email: "a@b.com",
      password: "123",
      imap_host: "imap.b.com",
      imap_port: 993,
      imap_security: "ssl",
      test_on_create: true,
    });
    await toolboxApi.deleteConnection(wsId, connId);
    await toolboxApi.testConnection(wsId, connId);
    await toolboxApi.listTargetAccounts(wsId);
    await toolboxApi.listJobs(wsId);
    await toolboxApi.getJob(wsId, jobId);
    await toolboxApi.listJobErrors(wsId, jobId);
    await toolboxApi.createJob(wsId, {
      connection_id: connId,
      target_webmail_account_id: "acc-1",
      options: {
        include_trash_spam: false,
        max_message_mb: 25,
        create_missing_folders: true,
      },
    });
    await toolboxApi.pauseJob(wsId, jobId);
    await toolboxApi.resumeJob(wsId, jobId);
    await toolboxApi.cancelJob(wsId, jobId);
    await toolboxApi.deltaSyncJob(wsId, jobId);
    await toolboxApi.getContaAzulOAuthConfig(wsId);
    await toolboxApi.updateContaAzulOAuthConfig(wsId, {
      client_id: "ca-cid",
      client_secret: "ca-sec",
      is_enabled: true,
    });
    await toolboxApi.revealContaAzulOAuthSecret(wsId);
    await toolboxApi.authorizeContaAzulOAuth(wsId, {
      return_path: "/tools/conexoes/conta-azul",
    });
    await toolboxApi.createContaAzulManualTokenConnection(wsId, {
      name: "Manual CA",
      access_token: "tok-manual",
    });
    await toolboxApi.listContaAzulConnections(wsId);
    await toolboxApi.testContaAzulConnection(wsId, connId);
    await toolboxApi.deleteContaAzulConnection(wsId, connId);
    await toolboxApi.previewContaAzulImport(wsId, connId, caOptions);
    await toolboxApi.listContaAzulJobs(wsId);
    await toolboxApi.getContaAzulJob(wsId, jobId);
    await toolboxApi.listContaAzulJobErrors(wsId, jobId);
    await toolboxApi.createContaAzulJob(wsId, { connection_id: connId, options: caOptions });
    await toolboxApi.pauseContaAzulJob(wsId, jobId);
    await toolboxApi.resumeContaAzulJob(wsId, jobId);
    await toolboxApi.cancelContaAzulJob(wsId, jobId);
    await toolboxApi.deltaSyncContaAzulJob(wsId, jobId);
    await toolboxApi.revertContaAzulJob(wsId, jobId);
    await toolboxApi.getContaAzulAttachmentsSummary(wsId);
    await toolboxApi.listContaAzulAttachments(wsId, { status: "pending" });
    await toolboxApi.syncContaAzulAttachments(wsId, { connection_id: connId });
    await toolboxApi.uploadContaAzulAttachmentsArchive(wsId, [
      new File(["abc"], "anexos.zip", { type: "application/zip" }),
    ]);
    await toolboxApi.uploadSingleContaAzulAttachment(
      wsId,
      "att-1",
      new File(["pdf"], "recibo.pdf", { type: "application/pdf" })
    );

    const allUrls = [
      ...mockGet.mock.calls.map((c) => c[0]),
      ...mockPost.mock.calls.map((c) => c[0]),
      ...mockPut.mock.calls.map((c) => c[0]),
      ...mockDelete.mock.calls.map((c) => c[0]),
    ];
    expect(allUrls).toHaveLength(40);
    for (const url of allUrls) {
      expect(typeof url).toBe("string");
      expect(url.startsWith(`/api/v1/workspaces/${wsId}/toolbox/`)).toBe(true);
    }
  });

  it("renderiza /tools/importar-emails, /tools/conexoes, /tools/conexoes/conta-azul?tab=importacoes e redireciona /tools/conta-azul", async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/google/config") || url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: false,
            effective_configured: false,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/google/callback",
          },
        };
      }
      return { data: [] };
    });

    mockSegments = ["tools", "importar-emails"];
    const view1 = renderToolBox();
    expect(screen.getByText("Importar E-mails")).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/jobs");
    });
    view1.unmount();

    // Rota legada /tools/conta-azul redireciona para /tools/conexoes/conta-azul
    mockSegments = ["tools", "conta-azul"];
    const viewRedirect = renderToolBox();
    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/tools/conexoes/conta-azul");
    });
    viewRedirect.unmount();

    // /tools/conexoes/conta-azul?tab=importacoes abre diretamente a aba Importações
    mockSegments = ["tools", "conexoes", "conta-azul"];
    window.history.replaceState({}, "", "/tools/conexoes/conta-azul?tab=importacoes");
    mockSearch = "?tab=importacoes";
    const view2 = renderToolBox();
    expect(screen.getByText("Conta Azul")).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/jobs");
    });
    expect(screen.getByText("Importações Conta Azul (API v2)")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ir para Conexão" })).toBeTruthy();
    view2.unmount();

    window.history.replaceState({}, "", "/tools/conexoes");
    mockSearch = "";
    mockSegments = ["tools", "conexoes"];
    const view3 = renderToolBox();
    expect(screen.getByText("Conexões Salvas")).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/connections");
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections"
      );
    });
    view3.unmount();
  });

  it("exibe banner de erro 403 com botão Tentar novamente nas telas sem falso estado vazio", async () => {
    const err403 = Object.assign(new Error("Forbidden"), {
      response: { status: 403, data: { detail: "Forbidden" } },
    });
    mockGet.mockRejectedValue(err403);

    const routeCases: string[][] = [
      ["tools", "importar-emails"],
      ["tools", "conexoes", "conta-azul"],
      ["tools", "conexoes"],
    ];

    for (const segs of routeCases) {
      mockSegments = segs;
      mockGet.mockClear();
      const view = renderToolBox();
      await waitFor(() => {
        expect(screen.getByRole("alert")).toBeTruthy();
      });
      expect(screen.getByText(/Acesso restrito a administradores do workspace/i)).toBeTruthy();
      expect(screen.queryByText(/Nenhuma importação encontrada/i)).toBeNull();
      expect(screen.queryByText(/Nenhuma migração Conta Azul encontrada/i)).toBeNull();
      expect(screen.queryByText(/Nenhuma conexão autenticada/i)).toBeNull();

      const retryBtn = screen.getByRole("button", { name: "Tentar novamente" });
      const callsBefore = mockGet.mock.calls.length;
      fireEvent.click(retryBtn);
      await waitFor(() => {
        expect(mockGet.mock.calls.length).toBeGreaterThan(callsBefore);
      });
      view.unmount();
    }
  });

  it("exibe banner de erro 500 e não quebra se payload inesperado não for array (ex: HTML)", async () => {
    const err500 = Object.assign(new Error("Server Error"), {
      response: { status: 500, data: { detail: "Falha interna no servidor." } },
    });
    mockGet.mockRejectedValueOnce(err500);
    mockSegments = ["tools", "importar-emails"];
    const errView = renderToolBox();
    await waitFor(() => {
      expect(screen.getByText("Falha interna no servidor.")).toBeTruthy();
    });
    errView.unmount();

    mockGet.mockResolvedValueOnce({ data: "<!doctype html><html><body>SPA</body></html>" });
    const htmlView = renderToolBox();
    await waitFor(() => {
      expect(screen.getByText("Nenhuma importação encontrada")).toBeTruthy();
    });
    htmlView.unmount();
  });

  it("oculta toolbox_conta_azul da sidebar, mantém toolbox_conexoes (com subNav) e posiciona brasilapi em Consultas", () => {
    const features = getRegisteredFeatures();
    const toolboxFeatures = features.filter((f) => f.appId === "toolbox");
    expect(toolboxFeatures.map((f) => ({ id: f.id, slug: f.slug, order: f.order }))).toEqual([
      { id: "toolbox", slug: "importar-emails", order: 1 },
      { id: "toolbox_conta_azul", slug: "conta-azul", order: 2 },
      { id: "toolbox_conexoes", slug: "conexoes", order: 3 },
      { id: "brasilapi", slug: "br", order: 10 },
    ]);

    expect(toolboxFeatures.find((f) => f.id === "toolbox_conta_azul")?.showInSidebar).toBe(false);
    expect(resolveFeatureBySlug("conta-azul", features, "toolbox")?.id).toBe("toolbox_conta_azul");
    const conexoesMeta = resolveFeatureBySlug("conexoes", features, "toolbox");
    expect(conexoesMeta?.id).toBe("toolbox_conexoes");
    expect(conexoesMeta?.subNav?.[0]?.items.map((item) => item.id)).toEqual([
      "todas",
      "email",
      "conta-azul",
    ]);

    const brasilapiMeta = resolveFeatureBySlug("br", features);
    expect(brasilapiMeta?.id).toBe("brasilapi");
    expect(brasilapiMeta?.appId).toBe("toolbox");
    expect(brasilapiMeta?.sidebarSection).toBe("Consultas");
    expect(resolveFeatureBySlug("brasilapi", features)?.id).toBe("brasilapi");
    expect(getFeatureBasePath(brasilapiMeta!, "cnpj")).toBe("/tools/br/cnpj");
  });

  it("separa Visão Geral, E-mail (+ Google OAuth) e Conta Azul (2 abas: Conexão & Permissões e Importações)", async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/google/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: false,
            effective_configured: false,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/google/callback",
          },
        };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: false,
            effective_configured: false,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
          },
        };
      }
      return { data: [] };
    });

    // 1. /tools/conexoes/todas: lista unificada sem cards OAuth empilhados
    mockSegments = ["tools", "conexoes", "todas"];
    const viewAll = renderToolBox();
    expect(screen.getByText("Conexões Salvas")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Conectar E-mail" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Conta Azul" })).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/connections");
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections"
      );
    });
    expect(screen.queryByText("Credenciais Google OAuth 2.0 do Workspace")).toBeNull();
    expect(screen.queryByText("Credenciais Conta Azul OAuth 2.0 (API v2)")).toBeNull();
    viewAll.unmount();

    // 2. /tools/conexoes/email: apenas E-mail + Google OAuth
    mockGet.mockClear();
    mockSegments = ["tools", "conexoes", "email"];
    const viewMail = renderToolBox();
    expect(screen.getByText("Conexões de E-mail")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Conectar E-mail" })).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/connections");
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/oauth/google/config"
      );
    });
    expect(screen.getByText("Credenciais Google OAuth 2.0 do Workspace")).toBeTruthy();
    expect(screen.queryByText("Credenciais Conta Azul OAuth 2.0 (API v2)")).toBeNull();
    expect(mockGet).not.toHaveBeenCalledWith(
      "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections"
    );
    viewMail.unmount();

    // 3. /tools/conexoes/conta-azul: 2 abas (Conexão & Permissões e Importações) + OAuth direto + Token manual
    mockGet.mockClear();
    mockSegments = ["tools", "conexoes", "conta-azul"];
    const viewCa = renderToolBox();
    expect(screen.getByText("Conta Azul")).toBeTruthy();
    expect(screen.getByTestId("conta-azul-tab-conexao")).toBeTruthy();
    expect(screen.getByTestId("conta-azul-tab-importacoes")).toBeTruthy();
    expect(screen.getByTestId("ca-authorize-direct-btn")).toBeTruthy();
    expect(screen.getByTestId("ca-manual-token-toggle")).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections"
      );
      expect(mockGet).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/oauth/conta-azul/config"
      );
    });
    expect(screen.getByText("Credenciais & Conexão Conta Azul (API v2)")).toBeTruthy();
    expect(screen.queryByText("Credenciais Google OAuth 2.0 do Workspace")).toBeNull();
    expect(mockGet).not.toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/connections");

    fireEvent.click(screen.getByTestId("conta-azul-tab-importacoes"));
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/jobs");
    });
    expect(screen.getByText("Importações Conta Azul (API v2)")).toBeTruthy();
    viewCa.unmount();
  });

  it("wizard trava conciliação unilateral, envia novos toggles e exibe amostra na prévia; drawer permite reverter job", async () => {
    const { ContaAzulImportWizardDialog } = await import(
      "../components/ContaAzulImportWizardDialog"
    );
    const { ContaAzulJobDetailDrawer } = await import("../components/ContaAzulJobDetailDrawer");

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections")) {
        return {
          data: [
            {
              id: "conn-ca-1",
              workspace_id: "ws-tb-1",
              provider: "conta_azul",
              name: "Minha Empresa CA",
              company_name: "Empresa CA",
              has_credentials: true,
              status: "connected",
              created_at: "2026-12-14T00:00:00Z",
              updated_at: "2026-12-14T00:00:00Z",
            },
          ],
        };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: true,
            workspace_override_configured: false,
            effective_configured: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
          },
        };
      }
      if (url.endsWith("/conta-azul/jobs/job-ca-1")) {
        return {
          data: {
            id: "job-ca-1",
            workspace_id: "ws-tb-1",
            connection_id: "conn-ca-1",
            connection_name: "Minha Empresa CA",
            provider: "conta_azul",
            status: "completed",
            options: {
              import_pessoas: true,
              import_accounts: true,
              import_categories: true,
              import_cost_centers: true,
              import_payables: false,
              import_receivables: true,
              period_mode: "all",
              status_filter: "all",
              conflict_mode: "upsert_imported",
              reconcile_balances: false,
            },
            stats_by_entity: {},
            total_discovered: 5,
            processed_count: 5,
            created_count: 5,
            updated_count: 0,
            skipped_count: 0,
            failed_count: 0,
            progress_percent: 100,
            runs_count: 1,
            created_at: "2026-12-14T00:00:00Z",
            updated_at: "2026-12-14T00:00:00Z",
          },
        };
      }
      return { data: [] };
    });

    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/preview")) {
        return {
          data: {
            counts: { receivables: 12 },
            total_estimated: 12,
            date_from: "2025-12-14",
            date_to: "2027-12-14",
            warnings: ["Conciliação automática desativada em importação unilateral."],
            effective_reconcile_balances: false,
            samples: {
              receivables: [
                {
                  id: "p-1",
                  description: "Mensalidade Exemplo",
                  party_name: "Cliente XPTO",
                  due_date: "2026-11-15",
                  amount: 350.0,
                  status: "EM_ABERTO",
                },
              ],
            },
          },
        };
      }
      if (url.endsWith("/revert")) {
        return {
          data: {
            job_id: "job-ca-1",
            status: "reverted",
            reverted_counts: { receivable: 5 },
            total_reverted: 5,
            skipped_modified_count: 0,
            warnings: [],
          },
        };
      }
      return { data: {} };
    });

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const wizardView = render(
      <QueryClientProvider client={queryClient}>
        <ContaAzulImportWizardDialog
          open={true}
          onClose={vi.fn()}
          workspaceId="ws-tb-1"
          initialConnectionId="conn-ca-1"
        />
      </QueryClientProvider>
    );

    // Desmarca Contas a Pagar deixando apenas Contas a Receber => trava conciliação unilateral
    const payablesSwitch = screen.getByText("Contas a Pagar + Rateios + Baixas");
    fireEvent.click(payablesSwitch);
    expect(
      screen.getByText(/Desativado automaticamente em importação unilateral/i)
    ).toBeTruthy();

    const previewBtn = screen.getByRole("button", { name: /Gerar Prévia/i }) as HTMLButtonElement;
    await waitFor(() => expect(previewBtn.disabled).toBe(false));
    fireEvent.click(previewBtn);
    await waitFor(() => {
      expect(screen.getByText("Mensalidade Exemplo")).toBeTruthy();
      expect(
        screen.getByText("Conciliação automática desativada em importação unilateral.")
      ).toBeTruthy();
    });
    wizardView.unmount();

    // Testa botão Reverter Importação no drawer
    const drawerView = render(
      <QueryClientProvider client={queryClient}>
        <ContaAzulJobDetailDrawer
          workspaceId="ws-tb-1"
          jobId="job-ca-1"
          onClose={vi.fn()}
        />
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Reverter Importação/i })).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: /Reverter Importação/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirmar Reversão/i }));
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/jobs/job-ca-1/revert"
      );
      expect(screen.getByText(/Importação revertida: 5 registro/i)).toBeTruthy();
    });
    drawerView.unmount();
  });

  it("refatora /tools/conexoes/conta-azul com olho no Client Secret, ativação, permissões, Testar API e busca condicional", async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections")) {
        return { data: [] };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            client_id: "ca-cid-saved-123",
            client_id_preview: "ca-cid-sav…",
            has_workspace_secret: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
            capabilities: {
              import_pessoas: true,
              import_accounts: true,
              import_categories: true,
              import_cost_centers: true,
              import_payables: true,
              import_receivables: true,
              import_transfers: true,
              allow_import: true,
              allow_delta_sync: true,
              allow_reconcile_balances: true,
              allow_revert: true,
            },
          },
        };
      }
      return { data: [] };
    });
    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/conta-azul/secret/reveal")) {
        return { data: { client_secret: "ca-secret-revelado-01" } };
      }
      return { data: {} };
    });
    mockPut.mockResolvedValue({
      data: {
        server_configured: false,
        workspace_override_configured: true,
        effective_configured: true,
        client_id: "ca-cid-saved-123",
        has_workspace_secret: true,
        is_enabled: true,
      },
    });

    mockSegments = ["tools", "conexoes", "conta-azul"];
    const view = renderToolBox();

    await waitFor(() => {
      expect((screen.getByLabelText("Conta Azul Client ID") as HTMLInputElement).value).toBe(
        "ca-cid-saved-123"
      );
    });

    // Busca fica oculta quando não há empresas conectadas
    expect(screen.queryByPlaceholderText("Buscar empresa Conta Azul...")).toBeNull();
    expect(screen.getByText("Permissões da Integração Conta Azul")).toBeTruthy();
    expect(screen.getByText("Módulos permitidos")).toBeTruthy();
    expect(screen.getByText("Transferências entre Contas")).toBeTruthy();
    expect(screen.getByText("Operações permitidas")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Testar API/i })).toBeTruthy();

    // Campo vazio com segredo salvo mostra placeholder mascarado e revela via POST ao clicar no olho
    const secretInput = screen.getByPlaceholderText("•••••••••••• (salvo)") as HTMLInputElement;
    expect(secretInput.type).toBe("password");

    const eyeBtn = screen.getByRole("button", { name: "Exibir chave" });
    fireEvent.click(eyeBtn);
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/oauth/conta-azul/secret/reveal"
      );
      expect(secretInput.value).toBe("ca-secret-revelado-01");
      expect(secretInput.type).toBe("text");
    });

    // Clicar no olho novamente sem editar limpa o campo e volta a password
    fireEvent.click(screen.getByRole("button", { name: "Ocultar chave" }));
    expect(secretInput.value).toBe("");
    expect(secretInput.type).toBe("password");

    // Digitar e alternar olho não faz nova chamada de rede
    mockPost.mockClear();
    fireEvent.change(secretInput, { target: { value: "novo-segredo-digitado" } });
    fireEvent.click(screen.getByRole("button", { name: "Exibir chave" }));
    expect(mockPost).not.toHaveBeenCalled();
    expect(secretInput.type).toBe("text");

    // Desmarca módulo Pessoas e operação Reversão de Importações e salva tudo em PUT único
    fireEvent.click(screen.getByRole("switch", { name: "Pessoas" }));
    fireEvent.click(screen.getByRole("switch", { name: "Reversão de Importações" }));
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(mockPut).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/oauth/conta-azul/config",
        expect.objectContaining({
          client_id: "ca-cid-saved-123",
          client_secret: "novo-segredo-digitado",
          is_enabled: true,
          capabilities: expect.objectContaining({
            import_pessoas: false,
            allow_revert: false,
            allow_import: true,
          }),
        })
      );
    });
    expect(secretInput.value).toBe("");
    expect(secretInput.type).toBe("password");
    view.unmount();
  });

  it("exibe busca, testa API com banner e aplica olho no Google OAuth; Wizard e Drawer respeitam permissões", async () => {
    const { ContaAzulImportWizardDialog } = await import(
      "../components/ContaAzulImportWizardDialog"
    );
    const { ContaAzulJobDetailDrawer } = await import("../components/ContaAzulJobDetailDrawer");

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections")) {
        return {
          data: [
            {
              id: "conn-ca-1",
              workspace_id: "ws-tb-1",
              provider: "conta_azul",
              name: "Empresa Matriz CA",
              company_name: "Matriz LTDA",
              has_credentials: true,
              status: "connected",
              created_at: "2026-12-14T00:00:00Z",
              updated_at: "2026-12-14T00:00:00Z",
            },
          ],
        };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            client_id: "ca-cid-1",
            has_workspace_secret: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
            capabilities: {
              import_pessoas: false,
              import_accounts: true,
              import_categories: true,
              import_cost_centers: true,
              import_payables: true,
              import_receivables: true,
              import_transfers: true,
              allow_import: true,
              allow_delta_sync: true,
              allow_reconcile_balances: true,
              allow_revert: false,
            },
          },
        };
      }
      if (url.endsWith("/oauth/google/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            has_workspace_secret: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/google/callback",
          },
        };
      }
      if (url.endsWith("/conta-azul/jobs/job-ca-1")) {
        return {
          data: {
            id: "job-ca-1",
            workspace_id: "ws-tb-1",
            connection_id: "conn-ca-1",
            connection_name: "Empresa Matriz CA",
            provider: "conta_azul",
            status: "completed",
            options: {},
            stats_by_entity: {},
            total_discovered: 1,
            processed_count: 1,
            created_count: 1,
            updated_count: 0,
            skipped_count: 0,
            failed_count: 0,
            progress_percent: 100,
            runs_count: 1,
            created_at: "2026-12-14T00:00:00Z",
            updated_at: "2026-12-14T00:00:00Z",
          },
        };
      }
      return { data: [] };
    });

    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections/conn-ca-1/test")) {
        return {
          data: {
            ok: true,
            message: "Conexão Conta Azul ativa (3 conta(s) financeira(s) localizada(s)).",
            accounts_count: 3,
          },
        };
      }
      if (url.endsWith("/oauth/google/secret/reveal")) {
        return { data: { client_secret: "GOCSPX-revelado-google" } };
      }
      return { data: {} };
    });

    // 1. Conta Azul com conexão: busca aparece e Testar API mostra banner
    mockSegments = ["tools", "conexoes", "conta-azul"];
    const caView = renderToolBox();
    await waitFor(() => {
      expect(screen.getByPlaceholderText("Buscar empresa Conta Azul...")).toBeTruthy();
    });
    const testBtn = screen.getByRole("button", { name: /Testar API/i });
    await waitFor(() => expect((testBtn as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(testBtn);
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections/conn-ca-1/test"
      );
      expect(
        screen.getByText("Conexão Conta Azul ativa (3 conta(s) financeira(s) localizada(s)).")
      ).toBeTruthy();
    });
    caView.unmount();

    // 2. Google OAuth também possui botão de olho que revela segredo salvo
    mockSegments = ["tools", "conexoes", "email"];
    const gView = renderToolBox();
    const gSecretInput = (await screen.findByPlaceholderText(
      "•••••••••••• (salvo)"
    )) as HTMLInputElement;
    fireEvent.click(screen.getByRole("button", { name: "Exibir chave" }));
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/oauth/google/secret/reveal"
      );
      expect(gSecretInput.value).toBe("GOCSPX-revelado-google");
    });
    gView.unmount();

    // 3. Wizard desabilita módulo bloqueado e Drawer oculta Reverter quando allow_revert=false
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wiz = render(
      <QueryClientProvider client={qc}>
        <ContaAzulImportWizardDialog
          open={true}
          onClose={vi.fn()}
          workspaceId="ws-tb-1"
          initialConnectionId="conn-ca-1"
        />
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(screen.getByText("Pessoas (Clientes / Fornecedores) (bloqueado)")).toBeTruthy();
    });
    wiz.unmount();

    const drw = render(
      <QueryClientProvider client={qc}>
        <ContaAzulJobDetailDrawer
          workspaceId="ws-tb-1"
          jobId="job-ca-1"
          onClose={vi.fn()}
        />
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Sincronizar Delta/i })).toBeTruthy();
    });
    expect(screen.queryByRole("button", { name: /Reverter Importação/i })).toBeNull();
    drw.unmount();
  });

  it("exibe erro 422 orientado dentro do MailImportWizardDialog sem fechar o modal e limpa erro ao editar ou trocar modo", async () => {
    const { MailImportWizardDialog } = await import("../components/MailImportWizardDialog");

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/google/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: false,
            effective_configured: false,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/google/callback",
          },
        };
      }
      return { data: [] };
    });

    const orientedMsg =
      "O Google Workspace/Gmail recusou a autenticação IMAP. Senhas comuns da conta Google não funcionam mais no IMAP: gere uma Senha de App de 16 caracteres.";
    mockPost.mockRejectedValueOnce({
      response: {
        status: 422,
        data: {
          error: "TOOLBOX_IMAP_AUTH_FAILED",
          message: orientedMsg,
        },
      },
    });

    const onClose = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wiz = render(
      <QueryClientProvider client={qc}>
        <MailImportWizardDialog open={true} onClose={onClose} workspaceId="ws-tb-1" />
      </QueryClientProvider>
    );

    const emailInput = await screen.findByPlaceholderText("nome@empresa.com.br");
    const passwordInput = screen.getByPlaceholderText("xxxx xxxx xxxx xxxx");
    fireEvent.change(emailInput, { target: { value: "milena@redepronta.com" } });
    fireEvent.change(passwordInput, { target: { value: "SenhaComum#2026" } });
    fireEvent.click(screen.getByRole("button", { name: /Conectar & Testar/i }));

    await waitFor(() => {
      expect(screen.getByText(orientedMsg)).toBeTruthy();
    });
    expect(onClose).not.toHaveBeenCalled();

    // Editar senha limpa o erro exibido
    fireEvent.change(passwordInput, { target: { value: "fjdr bwyk gbiy ooop" } });
    await waitFor(() => {
      expect(screen.queryByText(orientedMsg)).toBeNull();
    });

    // Novo erro exibido e limpo ao alternar para Google OAuth 2.0
    mockPost.mockRejectedValueOnce({
      response: {
        status: 422,
        data: {
          error: "TOOLBOX_IMAP_AUTH_FAILED",
          message: orientedMsg,
        },
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /Conectar & Testar/i }));
    await waitFor(() => {
      expect(screen.getByText(orientedMsg)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Google OAuth 2\.0/i }));
    await waitFor(() => {
      expect(screen.queryByText(orientedMsg)).toBeNull();
    });

    wiz.unmount();
  });

  it("permite conectar com Token manual, inicia OAuth direto e mantém /tools/conexoes/conta-azul no callback sem abrir wizard", async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections")) {
        return { data: [] };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            client_id: "ca-cid-direct",
            has_workspace_secret: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
          },
        };
      }
      return { data: [] };
    });

    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections/manual-token")) {
        return {
          data: {
            id: "conn-manual-1",
            workspace_id: "ws-tb-1",
            provider: "conta_azul",
            name: "Empresa Token Manual",
            company_name: "Empresa Manual LTDA",
            has_credentials: true,
            status: "connected",
            created_at: "2026-12-15T00:00:00Z",
            updated_at: "2026-12-15T00:00:00Z",
          },
        };
      }
      if (url.endsWith("/oauth/conta-azul/authorize")) {
        return {
          data: {
            authorization_url: "https://login.contaazul.com/#/oauth/authorize?client_id=ca-cid-direct",
            state: "st-1",
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
          },
        };
      }
      return { data: {} };
    });

    mockSegments = ["tools", "conexoes", "conta-azul"];
    window.history.replaceState(
      {},
      "",
      "/tools/conexoes/conta-azul?oauth=connected&provider=conta_azul&connection_id=conn-oauth-1"
    );
    mockSearch = "?oauth=connected&provider=conta_azul&connection_id=conn-oauth-1";
    const view = renderToolBox();

    // Callback OAuth permanece na aba Conexão & Permissões com banner e SEM abrir modal de importação
    await waitFor(() => {
      expect(screen.getByText(/Empresa Conta Azul autorizada com sucesso/i)).toBeTruthy();
    });
    expect(screen.queryByText(/Escopo & Regras/i)).toBeNull();

    // Token manual expansível -> Validar e Conectar envia POST /manual-token
    const manualToggle = screen.getByTestId("ca-manual-token-toggle") as HTMLButtonElement;
    await waitFor(() => expect(manualToggle.disabled).toBe(false));
    fireEvent.click(manualToggle);
    const manualForm = screen.getByTestId("ca-manual-token-form");
    expect(manualForm).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Nome da empresa"), {
      target: { value: "Empresa Token Manual" },
    });
    fireEvent.change(screen.getByLabelText("Access Token"), {
      target: { value: "Bearer tok-manual-123" },
    });
    fireEvent.click(screen.getByTestId("ca-manual-token-submit-btn"));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections/manual-token",
        expect.objectContaining({
          name: "Empresa Token Manual",
          access_token: "Bearer tok-manual-123",
        })
      );
    });
    view.unmount();
  });

  it("resolve sub-abas de BrasilApiView sob /tools/br/* e parseAppRouteSegments preserva rota legada /br/*", () => {
    const features = getRegisteredFeatures();
    const parsedLegacy = parseAppRouteSegments(["br", "cnpj"]);
    expect(parsedLegacy.isAppRoute).toBe(false);
    expect(resolveFeatureBySlug(parsedLegacy.sliceSegment, features)?.appId).toBe("toolbox");

    const cases: Array<[string[], string]> = [
      [["tools", "br", "cnpj"], "Consultar CNPJ na Receita Federal (BrasilAPI v1)"],
      [["tools", "br", "cep-ddd"], "Consulta CEP v2 (Multi-Provider + Coordenadas GPS)"],
      [["tools", "br", "feriados"], "Calendário de Feriados Nacionais (Integrado à Agenda do Conversa)"],
      [["tools", "br", "bancos-ibge"], "Catálogo de Bancos Brasileiros (COMPE & ISPB)"],
    ];

    for (const [segs, expectedHeading] of cases) {
      mockSegments = segs;
      const view = render(<BrasilApiView />);
      expect(screen.getByText(expectedHeading)).toBeTruthy();
      view.unmount();
    }
  });

  it("exibe status Expirado, dispara Reautorizar OAuth com reconnect_connection_id e abre Wizard com period_mode=all + replace_seed_catalogs automatico", async () => {
    const { ContaAzulImportWizardDialog } = await import(
      "../components/ContaAzulImportWizardDialog"
    );
    const finEmptyFlag = { value: true };
    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            client_id: "ca-cid-v2",
            client_id_preview: "ca-cid-v2",
            has_workspace_secret: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
            capabilities: {
              import_pessoas: true,
              import_accounts: true,
              import_categories: true,
              import_cost_centers: true,
              import_payables: true,
              import_receivables: true,
              import_transfers: true,
              allow_import: true,
              allow_delta_sync: true,
              allow_reconcile_balances: true,
              allow_revert: true,
            },
            financas_entries_count: finEmptyFlag.value ? 0 : 12,
            financas_is_empty: finEmptyFlag.value,
          },
        };
      }
      if (url.endsWith("/conta-azul/connections")) {
        return {
          data: [
            {
              id: "conn-exp-1",
              workspace_id: "ws-tb-1",
              provider: "conta_azul",
              name: "Matriz Expirada",
              company_name: "Empresa Expirada LTDA",
              has_credentials: true,
              status: "expired",
              last_error: "Refresh token expirado.",
              created_at: "2026-12-18T00:00:00Z",
              updated_at: "2026-12-18T00:00:00Z",
            },
          ],
        };
      }
      if (url.endsWith("/conta-azul/jobs")) {
        return { data: [] };
      }
      return { data: {} };
    });

    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/oauth/conta-azul/authorize")) {
        return {
          data: {
            authorization_url: "https://login.contaazul.com/#/oauth/authorize?client_id=ca-cid-v2",
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
          },
        };
      }
      if (url.endsWith("/preview")) {
        return {
          data: {
            counts: { receivables: 5 },
            total_estimated: 5,
            date_from: "2000-01-01",
            date_to: "2036-12-18",
            warnings: [],
            effective_reconcile_balances: true,
            samples: {},
          },
        };
      }
      return { data: {} };
    });

    mockSegments = ["tools", "conexoes", "conta-azul"];
    const view = renderToolBox();

    await waitFor(() => {
      expect(screen.getByText("Expirado")).toBeTruthy();
      expect(screen.getByText("Refresh token expirado.")).toBeTruthy();
    });

    const menuTrigger = document.querySelector(
      "table tbody button[aria-haspopup='menu'], table tbody button"
    ) as HTMLElement | null;
    if (menuTrigger) {
      fireEvent.click(menuTrigger);
      const reauthBtn = await screen.findByText("Reautorizar OAuth");
      fireEvent.click(reauthBtn);
      await waitFor(() => {
        expect(mockPost).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-tb-1/toolbox/oauth/conta-azul/authorize",
          expect.objectContaining({
            reconnect_connection_id: "conn-exp-1",
            connection_name: "Matriz Expirada",
          })
        );
      });
    }
    view.unmount();

    const qc1 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wiz1 = render(
      <QueryClientProvider client={qc1}>
        <ContaAzulImportWizardDialog
          open={true}
          onClose={vi.fn()}
          workspaceId="ws-tb-1"
          initialConnectionId="conn-exp-1"
        />
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(screen.getByText("Histórico completo")).toBeTruthy();
      expect(
        screen
          .getByRole("switch", {
            name: /Substituir cadastros padrão sem uso pelos do Conta Azul/i,
          })
          .getAttribute("aria-checked")
      ).toBe("true");
    });
    const prevBtn1 = screen.getByRole("button", { name: /Gerar Prévia/i }) as HTMLButtonElement;
    await waitFor(() => expect(prevBtn1.disabled).toBe(false));
    fireEvent.click(prevBtn1);
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections/conn-exp-1/preview",
        {
          options: expect.objectContaining({
            period_mode: "all",
            replace_seed_catalogs: true,
          }),
        }
      );
    });
    wiz1.unmount();

    finEmptyFlag.value = false;
    mockPost.mockClear();
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wiz2 = render(
      <QueryClientProvider client={qc2}>
        <ContaAzulImportWizardDialog
          open={true}
          onClose={vi.fn()}
          workspaceId="ws-tb-1"
          initialConnectionId="conn-exp-1"
        />
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(screen.getByText("Histórico completo")).toBeTruthy();
      expect(
        screen
          .getByRole("switch", {
            name: /Substituir cadastros padrão sem uso pelos do Conta Azul/i,
          })
          .getAttribute("aria-checked")
      ).toBe("false");
    });
    const prevBtn2 = screen.getByRole("button", { name: /Gerar Prévia/i }) as HTMLButtonElement;
    await waitFor(() => expect(prevBtn2.disabled).toBe(false));
    fireEvent.click(prevBtn2);
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/connections/conn-exp-1/preview",
        {
          options: expect.objectContaining({
            period_mode: "all",
            replace_seed_catalogs: false,
          }),
        }
      );
    });
    wiz2.unmount();
  });

  it("exibe página/janela atual, last_error, Último sinal no drawer e ação Retomar funcional", async () => {
    const { ContaAzulJobsPanel } = await import("../components/ContaAzulJobsPanel");
    const { ContaAzulJobDetailDrawer } = await import("../components/ContaAzulJobDetailDrawer");

    const failedJobPayload = {
      id: "job-ca-fail-1",
      workspace_id: "ws-tb-1",
      connection_id: "conn-ca-1",
      connection_name: "Conta Azul Matriz",
      provider: "conta_azul",
      status: "failed",
      options: {
        import_pessoas: true,
        import_accounts: true,
        import_categories: true,
        import_cost_centers: true,
        import_payables: true,
        import_receivables: true,
        import_transfers: true,
        period_mode: "all",
        status_filter: "all",
        conflict_mode: "create_only",
        reconcile_balances: true,
      },
      stats_by_entity: {
        person: { created: 43, updated: 0, skipped: 7, failed: 1 },
      },
      total_discovered: 1084,
      processed_count: 50,
      created_count: 43,
      updated_count: 0,
      skipped_count: 7,
      failed_count: 1,
      progress_percent: 4.6,
      current_stage: "payables",
      current_page: 3,
      current_window_index: 1,
      total_windows: 22,
      current_window_label: "01/01/2016 a 30/12/2016",
      last_error: "Falha ao processar lote da página 3.",
      heartbeat_at: "2026-12-19T20:10:00Z",
      runs_count: 1,
      created_at: "2026-12-19T20:00:00Z",
      updated_at: "2026-12-19T20:10:00Z",
    };

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/jobs")) {
        return { data: [failedJobPayload] };
      }
      if (url.endsWith("/conta-azul/jobs/job-ca-fail-1")) {
        return { data: failedJobPayload };
      }
      if (url.endsWith("/conta-azul/jobs/job-ca-fail-1/errors")) {
        return { data: [] };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
            capabilities: {
              allow_import: true,
              allow_delta_sync: true,
              allow_reconcile_balances: true,
              allow_revert: true,
            },
          },
        };
      }
      return { data: [] };
    });
    mockPost.mockResolvedValue({ data: { ...failedJobPayload, status: "pending" } });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const panelView = render(
      <QueryClientProvider client={qc}>
        <ContaAzulJobsPanel workspaceId="ws-tb-1" />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByText(/pág\. 3 · janela 2\/22 \(01\/01\/2016 a 30\/12\/2016\)/i)
      ).toBeTruthy();
      expect(screen.getByText("Falha ao processar lote da página 3.")).toBeTruthy();
    });

    const menuTrigger = document.querySelector(
      "table tbody button[aria-haspopup='menu'], table tbody button:last-child"
    ) as HTMLElement | null;
    expect(menuTrigger).toBeTruthy();
    if (menuTrigger) {
      fireEvent.click(menuTrigger);
      const resumeItem = await screen.findByText("Retomar");
      fireEvent.click(resumeItem);
      await waitFor(() => {
        expect(mockPost).toHaveBeenCalledWith(
          "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/jobs/job-ca-fail-1/resume"
        );
      });
    }
    panelView.unmount();

    const drawerView = render(
      <QueryClientProvider client={qc}>
        <ContaAzulJobDetailDrawer
          workspaceId="ws-tb-1"
          jobId="job-ca-fail-1"
          onClose={vi.fn()}
        />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Último sinal:/i)).toBeTruthy();
      expect(
        screen.getByText(/Contas a Pagar & Rateios · pág\. 3 · janela 2\/22/i)
      ).toBeTruthy();
      expect(screen.getByRole("button", { name: /Retomar/i })).toBeTruthy();
    });
    drawerView.unmount();
  });

  it("renderiza aba Anexos em /tools/conexoes/conta-azul?tab=anexos, sincroniza via API v2 e exibe relatório de ZIP", async () => {
    window.history.replaceState({}, "", "/tools/conexoes/conta-azul?tab=anexos");
    mockSegments = ["tools", "conexoes", "conta-azul"];
    mockSearch = "?tab=anexos";

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/connections")) {
        return {
          data: [
            {
              id: "conn-att-1",
              workspace_id: "ws-tb-1",
              provider: "conta_azul",
              name: "Conta Azul Matriz",
              company_name: "Matriz LTDA",
              has_credentials: true,
              status: "connected",
              created_at: "2026-12-20T00:00:00Z",
              updated_at: "2026-12-20T00:00:00Z",
            },
          ],
        };
      }
      if (url.endsWith("/oauth/conta-azul/config")) {
        return {
          data: {
            server_configured: false,
            workspace_override_configured: true,
            effective_configured: true,
            is_enabled: true,
            redirect_uri: "https://sf.redepronta.com/api/v1/toolbox/oauth/conta-azul/callback",
            capabilities: {
              allow_import: true,
              allow_delta_sync: true,
              allow_reconcile_balances: true,
              allow_revert: true,
            },
          },
        };
      }
      if (url.endsWith("/conta-azul/attachments")) {
        return {
          data: {
            total: 2,
            summary: {
              total: 2,
              linked: 1,
              pending_file: 1,
              external_link: 0,
              download_failed: 0,
              entries_with_pending: 1,
              active_sync_job_id: null,
            },
            items: [
              {
                id: "att-row-1",
                workspace_id: "ws-tb-1",
                provider: "conta_azul",
                external_attachment_id: "ext-1",
                external_parcela_id: "parc-1",
                source_scope: "baixa",
                entry_id: "entry-1",
                entry_type: "payable",
                entry_description: "REF OBRAS - MARINALDO",
                entry_due_date: "2026-09-25",
                filename: "06.08.2026 ADIANTAMENTO MARINALDO.jpeg",
                attachment_type: "RECIBO",
                content_kind: "FILE",
                status: "pending_file",
                created_at: "2026-12-20T00:00:00Z",
                updated_at: "2026-12-20T00:00:00Z",
              },
            ],
          },
        };
      }
      return { data: [] };
    });

    mockPost.mockImplementation(async (url: string) => {
      if (url.endsWith("/conta-azul/attachments/sync")) {
        return { data: { id: "sync-job-1", status: "pending" } };
      }
      if (url.endsWith("/conta-azul/attachments/upload-archive")) {
        return {
          data: {
            processed_files: 2,
            matched_files: 1,
            linked_attachments_count: 1,
            already_linked_count: 0,
            unmatched_files: ["nao_encontrado.pdf"],
            errors: [],
            matches: [
              {
                filename: "06.08.2026 ADIANTAMENTO MARINALDO.jpeg",
                matched_count: 1,
                stored_file_id: "file-1",
                entry_ids: ["entry-1"],
              },
            ],
          },
        };
      }
      return { data: {} };
    });

    const view = renderToolBox();

    await waitFor(() => {
      expect(screen.getByTestId("conta-azul-tab-anexos").getAttribute("aria-selected")).toBe("true");
      expect(screen.getByText("06.08.2026 ADIANTAMENTO MARINALDO.jpeg")).toBeTruthy();
      expect(screen.getByText("REF OBRAS - MARINALDO")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("conta-azul-sync-attachments-btn"));
    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/attachments/sync",
        { connection_id: "conn-att-1" }
      );
    });

    const archiveInput = screen.getByTestId("conta-azul-archive-input") as HTMLInputElement;
    fireEvent.change(archiveInput, {
      target: {
        files: [new File(["zipdata"], "anexos.zip", { type: "application/zip" })],
      },
    });

    await waitFor(() => {
      expect(screen.getByTestId("conta-azul-upload-report")).toBeTruthy();
      expect(screen.getByText(/nao_encontrado\.pdf/i)).toBeTruthy();
    });
    view.unmount();
  });

  it("exibe coluna Data do Erro, horários do job e filtro rápido no modal Detalhes & Erros", async () => {
    const jobFixture = {
      id: "job-err-1",
      workspace_id: "ws-tb-1",
      connection_id: "conn-1",
      target_webmail_account_id: "acc-1",
      target_email: "mauricio@uai21.com",
      source_email: "milena@redepronta.com",
      provider: "gmail_imap",
      status: "running",
      options: {
        include_trash_spam: false,
        max_message_mb: 50,
        create_missing_folders: false,
      },
      total_discovered: 10019,
      processed_count: 10019,
      imported_count: 2500,
      skipped_count: 1,
      failed_count: 1,
      bytes_imported: 401683399,
      progress_percent: 25.0,
      current_folder: "INBOX",
      last_error: "Aguardando liberação de cota temporária do Stalwart (retomada automática em 60s).",
      started_at: "2026-12-15T19:45:10Z",
      finished_at: null,
      heartbeat_at: "2026-12-26T18:57:35Z",
      runs_count: 3,
      created_at: "2026-12-15T19:45:10Z",
      updated_at: "2026-12-26T18:57:35Z",
    };

    const errorsFixture = [
      {
        id: "err-1",
        external_key: "gm:1001",
        subject: "Proposta Comercial",
        status: "failed",
        size_bytes: 204800,
        error_message: "Falha temporária no upload da mensagem",
        stalwart_email_id: null,
        created_at: "2026-12-15T19:49:10Z",
        updated_at: "2026-12-26T18:55:20Z",
      },
      {
        id: "err-2",
        external_key: "gm:1002",
        subject: "Backup Gigante",
        status: "skipped_too_large",
        size_bytes: 62914560,
        error_message: "Mensagem excede limite de 50 MB.",
        stalwart_email_id: null,
        created_at: "2026-12-20T15:46:00Z",
        updated_at: "2026-12-20T15:46:00Z",
      },
    ];

    mockGet.mockImplementation(async (url: string) => {
      if (url.endsWith("/toolbox/jobs")) {
        return { data: [jobFixture] };
      }
      if (url.endsWith("/toolbox/jobs/job-err-1")) {
        return { data: jobFixture };
      }
      if (url.includes("/toolbox/jobs/job-err-1/errors")) {
        return { data: errorsFixture };
      }
      return { data: [] };
    });

    mockSegments = ["tools", "importar-emails"];
    const view = renderToolBox();

    const jobBtn = await screen.findByText("milena@redepronta.com → mauricio@uai21.com");
    fireEvent.click(jobBtn);

    await waitFor(() => {
      expect(screen.getByText("Data do Erro")).toBeTruthy();
      expect(screen.getByText("Proposta Comercial")).toBeTruthy();
      expect(screen.getByText("Backup Gigante")).toBeTruthy();
    });

    expect(screen.getByText(/Início:/i)).toBeTruthy();
    expect(screen.getByText(/Última atividade:/i)).toBeTruthy();
    expect(screen.getByText(/1ª:/i)).toBeTruthy();
    expect(screen.getAllByText(/\d{2}\/\d{2}\/2026/).length).toBeGreaterThanOrEqual(2);

    const searchInput = screen.getByPlaceholderText(
      "Filtrar por assunto, chave, motivo ou data..."
    );
    fireEvent.change(searchInput, { target: { value: "Proposta" } });
    expect(screen.getByText("Proposta Comercial")).toBeTruthy();
    expect(screen.queryByText("Backup Gigante")).toBeNull();

    fireEvent.change(searchInput, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Acima do limite" }));
    expect(screen.getByText("Backup Gigante")).toBeTruthy();
    expect(screen.queryByText("Proposta Comercial")).toBeNull();

    view.unmount();
  });
});
