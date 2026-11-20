import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import { ShareLinkCreateModal } from "@/features/storage/components/StorageModals";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import rawConfig from "../../../../vite.config.ts?raw";

const mockWs = {
  id: "ws-qshare-1",
  name: "Workspace QuickShare",
  slug: "ws-qshare",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-19T00:00:00Z",
};

const mockNavigate = vi.fn();

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
    navigate: mockNavigate,
  }),
}));

describe("Tarefa #158 — Envio Rápido unificado no Estúdio AttachmentModal + Links Curtos /s/...", () => {
  let writeTextSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    writeTextSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });
    if (typeof URL.createObjectURL !== "function") {
      Object.defineProperty(URL, "createObjectURL", {
        configurable: true,
        writable: true,
        value: vi.fn(() => "blob:mock-preview-url"),
      });
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-preview-url");
    }
    if (typeof URL.revokeObjectURL !== "function") {
      Object.defineProperty(URL, "revokeObjectURL", {
        configurable: true,
        writable: true,
        value: vi.fn(),
      });
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    }
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
  });

  afterEach(() => {
    cleanup();
  });

  it("faz upload imediato no Ctrl+V mantendo a imagem no Palco (Girar/Recortar) e salva edição ao vivo no mesmo link /s/TOKEN", async () => {
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });
    const onClose = vi.fn();
    const initialFilePayload = {
      id: "file-img-1",
      code: "ARQ-0101",
      uploaded_by_user_id: "u-1",
      folder_id: "fld-envios-1",
      scope: "shared",
      filename: "captura_20261119_080000.png",
      content_type: "image/png",
      file_size_bytes: 2048,
      storage_backend: "local",
      is_public: false,
      tags: [],
      metadata_json: {},
      download_url: "/api/v1/storage/files/file-img-1/download",
      created_at: "2026-11-19T08:00:00Z",
    };
    const initialSharePayload = {
      id: "sh-1",
      workspace_id: mockWs.id,
      token: "aB3xY9",
      share_url: "https://dev-softforge.redepronta.com/s/aB3xY9",
      file_id: "file-img-1",
      target_name: "captura_20261119_080000.png",
      target_type: "file",
      has_password: false,
      download_count: 0,
      is_active: true,
      is_expired: false,
      created_at: "2026-11-19T08:00:00Z",
    };

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        folder_id: "fld-envios-1",
        folder_name: "Envios Rápidos",
        file: initialFilePayload,
        share: initialSharePayload,
      },
    } as never);

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockResolvedValueOnce({ data: initialFilePayload } as never)
      .mockResolvedValueOnce({
        data: {
          ...initialSharePayload,
          has_password: true,
        },
      } as never)
      .mockResolvedValueOnce({ data: initialFilePayload } as never)
      .mockResolvedValueOnce({
        data: {
          ...initialSharePayload,
          has_password: false,
        },
      } as never);

    render(
      <AttachmentModal
        open={true}
        onClose={onClose}
        workspaceId={mockWs.id}
        quickShareMode={true}
      />
    );

    // Por padrão antes do upload, "Proteger com senha" vem desligado e sem <input type="password"> no DOM
    const switchBefore = screen.getByRole("switch", { name: /Proteger com senha/i });
    expect(switchBefore).toHaveAttribute("aria-checked", "false");
    expect(document.querySelector('input[type="password"]')).toBeNull();

    const pngFile = new File(["png-bytes"], "image.png", { type: "image/png" });
    fireEvent.paste(window, {
      clipboardData: {
        files: [pngFile],
        items: [{ kind: "file", type: "image/png", getAsFile: () => pngFile }],
      },
    });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/quick-share/file`,
        expect.any(FormData),
        expect.any(Object)
      );
    });

    expect(
      await screen.findByDisplayValue("https://dev-softforge.redepronta.com/s/aB3xY9")
    ).toBeInTheDocument();
    expect(writeTextSpy).toHaveBeenCalledWith(
      "https://dev-softforge.redepronta.com/s/aB3xY9"
    );

    // Mantém a imagem aberta no Palco com ferramentas Girar e Recortar
    expect(screen.getByRole("button", { name: /^Girar$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Recortar$/i })).toBeInTheDocument();

    // Esconde metadados avançados por padrão, expandindo sob demanda
    expect(screen.queryByText(/Pessoas Vinculadas/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Expandir metadados completos/i }));
    expect(await screen.findByText(/Pessoas Vinculadas/i)).toBeInTheDocument();

    // Mesmo após gerar /s/TOKEN, "Proteger com senha" continua desligado e sem campo de senha visível
    const passwordSwitch = screen.getByRole("switch", { name: /Proteger com senha/i });
    expect(passwordSwitch).toHaveAttribute("aria-checked", "false");
    expect(document.querySelector('input[type="password"]')).toBeNull();

    // Marca "Proteger com senha", digita a senha e salva mantendo o mesmo link curto /s/aB3xY9
    await user.click(passwordSwitch);
    expect(passwordSwitch).toHaveAttribute("aria-checked", "true");
    const pwdInput = await screen.findByPlaceholderText(/Digite a senha de acesso/i);
    await user.type(pwdInput, "segredo123");
    await user.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/files/file-img-1`,
        expect.any(Object)
      );
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/shares/sh-1`,
        expect.objectContaining({
          password: "segredo123",
          clear_password: false,
        })
      );
    });
    expect(onClose).not.toHaveBeenCalled();
    expect(
      screen.getByDisplayValue("https://dev-softforge.redepronta.com/s/aB3xY9")
    ).toBeInTheDocument();

    // Desmarcar "Proteger com senha" oculta o campo e envia clear_password: true ao salvar
    const activeSwitch = screen.getByRole("switch", { name: /Proteger com senha/i });
    expect(activeSwitch).toHaveAttribute("aria-checked", "true");
    await user.click(activeSwitch);
    expect(activeSwitch).toHaveAttribute("aria-checked", "false");
    expect(document.querySelector('input[type="password"]')).toBeNull();

    await user.click(screen.getByRole("button", { name: /^Salvar$/i }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenLastCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/shares/sh-1`,
        expect.objectContaining({
          password: undefined,
          clear_password: true,
        })
      );
    });
  });

  it("abre editor de Texto/Markdown no Palco ao colar texto (Ctrl+V), gera /s/TOKEN no Ctrl+Enter e navega para /arq/links", async () => {
    const user = userEvent.setup();
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });
    const onClose = vi.fn();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        folder_id: "fld-envios-1",
        folder_name: "Envios Rápidos",
        file: {
          id: "file-txt-1",
          code: "ARQ-0102",
          uploaded_by_user_id: "u-1",
          folder_id: "fld-envios-1",
          scope: "shared",
          filename: "nota_20261119_080100.md",
          content_type: "text/markdown; charset=utf-8",
          file_size_bytes: 34,
          storage_backend: "local",
          is_public: false,
          tags: [],
          metadata_json: {},
          download_url: "/api/v1/storage/files/file-txt-1/download",
          created_at: "2026-11-19T08:01:00Z",
        },
        share: {
          id: "sh-2",
          workspace_id: mockWs.id,
          token: "mN7pQ2",
          share_url: "https://dev-softforge.redepronta.com/s/mN7pQ2",
          file_id: "file-txt-1",
          target_name: "nota_20261119_080100.md",
          target_type: "file",
          has_password: false,
          download_count: 0,
          is_active: true,
          is_expired: false,
          created_at: "2026-11-19T08:01:00Z",
        },
      },
    } as never);

    render(
      <AttachmentModal
        open={true}
        onClose={onClose}
        workspaceId={mockWs.id}
        quickShareMode={true}
      />
    );

    // Ctrl+V de texto no Palco vazio detecta e abre o editor Markdown no próprio Palco
    fireEvent.paste(window, {
      clipboardData: {
        items: [],
        files: [],
        getData: (type: string) => (type === "text/plain" ? "# Resumo do dia" : ""),
      },
    });

    const textarea = await screen.findByLabelText(/Conteúdo para compartilhar/i);
    expect(textarea).toHaveValue("# Resumo do dia");

    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/quick-share/text`,
        expect.objectContaining({
          content: "# Resumo do dia",
          format: "md",
        })
      );
    });

    expect(
      await screen.findByDisplayValue("https://dev-softforge.redepronta.com/s/mN7pQ2")
    ).toBeInTheDocument();
    expect(writeTextSpy).toHaveBeenCalledWith(
      "https://dev-softforge.redepronta.com/s/mN7pQ2"
    );

    await user.click(screen.getByRole("button", { name: /Ver em Links/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/arq/links");
  });

  it("não intercepta /src/main.tsx nem rotas SPA /sup/* no server.proxy do Vite, mantendo /s/<token> e /health ativos", () => {
    const proxyStart = rawConfig.indexOf("proxy:");
    expect(proxyStart).toBeGreaterThan(-1);

    const openBrace = rawConfig.indexOf("{", proxyStart);
    let depth = 0;
    let closeBrace = -1;
    for (let i = openBrace; i < rawConfig.length; i += 1) {
      if (rawConfig[i] === "{") depth += 1;
      else if (rawConfig[i] === "}") {
        depth -= 1;
        if (depth === 0) {
          closeBrace = i;
          break;
        }
      }
    }
    expect(closeBrace).toBeGreaterThan(openBrace);

    const proxyBlock = rawConfig.slice(openBrace + 1, closeBrace);
    const proxyKeys = Array.from(proxyBlock.matchAll(/["']([^"']+)["']\s*:\s*\{/g)).map(
      (match) => match[1]
    );
    expect(proxyKeys).toContain("/api");

    const doesViteProxyMatch = (url: string): boolean =>
      proxyKeys.some(
        (ctx) => (ctx.startsWith("^") && new RegExp(ctx).test(url)) || url.startsWith(ctx)
      );

    expect(doesViteProxyMatch("/src/main.tsx")).toBe(false);
    expect(doesViteProxyMatch("/src/App.tsx")).toBe(false);
    expect(doesViteProxyMatch("/sup/saldos")).toBe(false);
    expect(doesViteProxyMatch("/seg")).toBe(false);
    expect(doesViteProxyMatch("/status")).toBe(false);
    expect(doesViteProxyMatch("/s")).toBe(false);
    expect(doesViteProxyMatch("/s/")).toBe(false);

    expect(doesViteProxyMatch("/s/Ab12Cd")).toBe(true);
    expect(doesViteProxyMatch("/s/Ab12Cd/raw")).toBe(true);
    expect(doesViteProxyMatch("/s/Ab12Cd?download=1")).toBe(true);
    expect(doesViteProxyMatch("/health")).toBe(true);
    expect(doesViteProxyMatch("/api/v1/health")).toBe(true);
  });

  it("ShareLinkCreateModal (/arq): opção Proteger com senha inicia desligada e só exibe o campo ao marcar", async () => {
    const user = userEvent.setup();
    const onSharePasswordChange = vi.fn();

    render(
      <ShareLinkCreateModal
        open={true}
        shareTargetFile={{
          id: "file-ext-1",
          uploaded_by_user_id: "u-1",
          filename: "relatorio.png",
          content_type: "image/png",
          file_size_bytes: 1024,
          storage_backend: "local",
          is_public: false,
          tags: [],
          metadata_json: {},
          download_url: "/api/v1/storage/files/file-ext-1/download",
          created_at: "2026-11-20T00:00:00Z",
        }}
        shareTargetFolder={null}
        createdShareLink={null}
        copiedTokenId={null}
        shareTitle="relatorio.png"
        onShareTitleChange={vi.fn()}
        shareExpiresHours="168"
        onShareExpiresHoursChange={vi.fn()}
        sharePassword=""
        onSharePasswordChange={onSharePasswordChange}
        shareMaxDownloads=""
        onShareMaxDownloadsChange={vi.fn()}
        savingShare={false}
        onCopyShareUrl={vi.fn()}
        onClose={vi.fn()}
        onSubmit={vi.fn()}
      />
    );

    const switchBtn = screen.getByRole("switch", { name: /Proteger com senha/i });
    expect(switchBtn).toHaveAttribute("aria-checked", "false");
    expect(document.querySelector('input[type="password"]')).toBeNull();

    await user.click(switchBtn);
    expect(switchBtn).toHaveAttribute("aria-checked", "true");
    expect(await screen.findByPlaceholderText(/Digite a senha de acesso/i)).toBeInTheDocument();

    await user.click(switchBtn);
    expect(switchBtn).toHaveAttribute("aria-checked", "false");
    expect(document.querySelector('input[type="password"]')).toBeNull();
    expect(onSharePasswordChange).toHaveBeenCalledWith("");
  });
});
