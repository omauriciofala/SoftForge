import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToolBoxView } from "../ToolBoxView";
import { toolboxApi } from "../toolboxApi";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPut = vi.fn();
const mockPatch = vi.fn();
const mockDelete = vi.fn();
const mockNavigate = vi.fn();

let mockSegments: string[] = ["tools", "importar-emails"];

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
    search: "",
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

  it("todos os 31 métodos de toolboxApi usam o prefixo /api/v1/workspaces/{wsId}/toolbox/", async () => {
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
    await toolboxApi.authorizeContaAzulOAuth(wsId, { return_path: "/tools/conta-azul" });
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

    const allUrls = [
      ...mockGet.mock.calls.map((c) => c[0]),
      ...mockPost.mock.calls.map((c) => c[0]),
      ...mockPut.mock.calls.map((c) => c[0]),
      ...mockDelete.mock.calls.map((c) => c[0]),
    ];
    expect(allUrls).toHaveLength(31);
    for (const url of allUrls) {
      expect(typeof url).toBe("string");
      expect(url.startsWith(`/api/v1/workspaces/${wsId}/toolbox/`)).toBe(true);
    }
  });

  it("renderiza /tools/importar-emails, /tools/conta-azul e /tools/conexoes com rotas /api/v1", async () => {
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

    mockSegments = ["tools", "conta-azul"];
    const view2 = renderToolBox();
    expect(screen.getByText("Importar Conta Azul")).toBeTruthy();
    await waitFor(() => {
      expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-tb-1/toolbox/conta-azul/jobs");
    });
    view2.unmount();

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

  it("exibe banner de erro 403 com botão Tentar novamente nas 3 telas sem falso estado vazio", async () => {
    const err403 = Object.assign(new Error("Forbidden"), {
      response: { status: 403, data: { detail: "Forbidden" } },
    });
    mockGet.mockRejectedValue(err403);

    for (const seg of ["importar-emails", "conta-azul", "conexoes"] as const) {
      mockSegments = ["tools", seg];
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
});
