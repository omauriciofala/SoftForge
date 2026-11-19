import fs from "node:fs";
import path from "node:path";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QuickShareModal } from "@/features/storage/components/QuickShareModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";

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

describe("Tarefa #156 — Envio Rápido na Topbar (Ctrl+V imagem e texto -> link curto /s/...)", () => {
  let writeTextSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    writeTextSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: writeTextSpy },
    });
  });

  it("faz upload imediato ao colar imagem via Ctrl+V e copia o link /s/TOKEN automaticamente", async () => {
    const onClose = vi.fn();
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValueOnce({
      data: {
        folder_id: "fld-envios-1",
        folder_name: "Envios Rápidos",
        file: {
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
        },
        share: {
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
        },
      },
    } as never);

    render(<QuickShareModal open={true} onClose={onClose} />);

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
    expect(
      screen.getByText(/Link curto gerado e copiado para a área de transferência/i)
    ).toBeInTheDocument();
  });

  it("gera link /s/TOKEN e copia para clipboard ao enviar texto/Markdown via Ctrl+Enter", async () => {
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

    render(<QuickShareModal open={true} onClose={onClose} />);

    await user.click(screen.getByRole("tab", { name: /Texto \/ Markdown/i }));
    const textarea = screen.getByLabelText(/Conteúdo para compartilhar/i);
    await user.type(textarea, "# Resumo do dia");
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
    const viteConfigPath = path.resolve(process.cwd(), "vite.config.ts");
    const rawConfig = fs.readFileSync(viteConfigPath, "utf8");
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
});
