import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { mockPdfDestroy, mockGetDocument } = vi.hoisted(() => ({
  mockPdfDestroy: vi.fn().mockResolvedValue(undefined),
  mockGetDocument: vi.fn(),
}));

vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: { workerSrc: "" },
  getDocument: mockGetDocument,
}));

vi.mock("pdfjs-dist/build/pdf.worker.min.mjs?url", () => ({
  default: "/assets/pdf.worker.mock.mjs",
}));

import { ChatDocumentCard } from "@/components/ui/chat-document-card";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-pdf-1",
  name: "SoftForge PDF",
  slug: "softforge-pdf",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
    navigate: vi.fn(),
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/features/conversa_inbox/components/chatContactCards", async (importOriginal) => {
  const actual = await importOriginal<Record<string, unknown>>();
  return {
    ...actual,
    useChatContactDirectory: () => ({
      directory: { byPhone: new Map(), contacts: [], persons: [] },
      refresh: vi.fn(),
      upsertSavedContact: vi.fn(),
    }),
  };
});

describe("EHB-SUY — <ChatDocumentCard />, <ChatPdfViewerModal /> e Menu de Seta", () => {
  beforeEach(() => {
    window.localStorage.setItem("softforge_access_token", "tok-pdf-test");
    Element.prototype.scrollIntoView = vi.fn();
    mockPdfDestroy.mockClear();
    mockGetDocument.mockReset().mockImplementation(() => ({
      promise: Promise.resolve({
        numPages: 3,
        destroy: mockPdfDestroy,
        getPage: vi.fn(async (pageNumber: number) => ({
          pageNumber,
          getViewport: ({ scale }: { scale: number }) => ({
            width: 595 * scale,
            height: 842 * scale,
          }),
          render: vi.fn().mockReturnValue({
            promise: Promise.resolve(),
            cancel: vi.fn(),
          }),
        })),
      }),
      destroy: vi.fn(),
    }));
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as never);
  });

  afterEach(() => {
    window.localStorage.removeItem("softforge_access_token");
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renderiza cartão PDF com miniatura e metadados, faz fallback no erro da imagem e não exibe botões inline", () => {
    const onClick = vi.fn();
    render(
      <ChatDocumentCard
        title="contrato_master.pdf"
        ext="PDF"
        mimeType="application/pdf"
        mediaUrl="/api/v1/storage/files/f-pdf-1/download"
        thumbnailUrl="/api/v1/storage/files/f-pdf-1/thumbnail"
        pageCount={3}
        fileSizeBytes={245760}
        storedFileCode="ARQ-0099"
        isOutbound={true}
        onClick={onClick}
      />
    );

    const card = screen.getByTestId("chat-document-card");
    expect(card).toHaveAttribute("data-variant", "pdf-thumb");
    expect(screen.getByText("3 páginas · 240 KB · PDF")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Abrir/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Baixar/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Encaminhar/i })).toBeNull();

    const thumbImg = card.querySelector("img");
    expect(thumbImg).not.toBeNull();
    expect(thumbImg?.getAttribute("src")).toContain(
      "/api/v1/storage/files/f-pdf-1/thumbnail?token=tok-pdf-test"
    );

    fireEvent.error(thumbImg!);
    expect(screen.getByTestId("chat-document-card")).toHaveAttribute("data-variant", "compact");
  });

  it("abre PDF no <ChatPdfViewerModal /> via Blob URL e planilha XLSX no Estúdio de Arquivos em /crm/inbox", async () => {
    const user = userEvent.setup();
    const pdfMsgId = "33333333-3333-4333-8333-333333333331";
    const xlsxMsgId = "33333333-3333-4333-8333-333333333332";
    const pdfFileId = "44444444-4444-4444-8444-444444444441";
    const xlsxFileId = "44444444-4444-4444-8444-444444444442";

    const createObjectUrlSpy = vi.fn(() => "blob:mock-pdf-1");
    const revokeObjectUrlSpy = vi.fn();
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: createObjectUrlSpy,
      revokeObjectURL: revokeObjectUrlSpy,
    });

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      arrayBuffer: async () => new TextEncoder().encode("%PDF-1.7\n").buffer,
    });
    vi.stubGlobal("fetch", fetchMock);

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: false } } as never;
      }
      if (url.includes("/conversa/threads/thr-pdf-1/messages")) {
        return {
          data: [
            {
              id: pdfMsgId,
              thread_id: "thr-pdf-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "document",
              body: "contrato.pdf",
              media_url: `/api/v1/storage/files/${pdfFileId}/download`,
              media_filename: "contrato.pdf",
              media_mime_type: "application/pdf",
              media_thumbnail_url: `/api/v1/storage/files/${pdfFileId}/thumbnail`,
              media_page_count: 3,
              media_file_size_bytes: 245760,
              stored_file_id: pdfFileId,
              stored_file_code: "ARQ-0099",
              status: "read",
              created_at: "2026-11-24T12:00:00Z",
            },
            {
              id: xlsxMsgId,
              thread_id: "thr-pdf-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente",
              message_type: "document",
              body: "planilha.xlsx",
              media_url: `/api/v1/storage/files/${xlsxFileId}/download`,
              media_filename: "planilha.xlsx",
              media_mime_type:
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
              media_file_size_bytes: 51200,
              stored_file_id: xlsxFileId,
              stored_file_code: "ARQ-0100",
              status: "read",
              created_at: "2026-11-24T12:05:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "thr-pdf-1",
              workspace_id: mockWs.id,
              contact_id: "cnt-pdf-1",
              contact_name: "Cliente PDF",
              contact_wa_identity: "5511999990000",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_preview: "Resumo recente",
              last_message_at: "2026-11-24T12:05:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/contacts/cnt-pdf-1")) {
        return {
          data: {
            id: "cnt-pdf-1",
            name: "Cliente PDF",
            wa_identity: "5511999990000",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      if (url.includes("/storage/by-code/ARQ-0100")) {
        return {
          data: {
            id: xlsxFileId,
            code: "ARQ-0100",
            workspace_id: mockWs.id,
            filename: "planilha.xlsx",
            content_type:
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            file_size_bytes: 51200,
            storage_backend: "local",
            is_public: false,
            scope: "module",
            tags: [],
            metadata_json: {},
            is_trashed: false,
            download_url: `/api/v1/storage/files/${xlsxFileId}/download`,
            created_at: "2026-11-24T12:05:00Z",
            updated_at: "2026-11-24T12:05:00Z",
          },
        } as never;
      }
      if (url.includes("/spreadsheet")) {
        return {
          data: {
            file_id: xlsxFileId,
            code: "ARQ-0100",
            filename: "planilha.xlsx",
            content_type:
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            file_size_bytes: 51200,
            max_rows_per_sheet: 500,
            sheets: [
              {
                name: "Resumo",
                total_rows: 1,
                total_cols: 1,
                truncated: false,
                rows: [["Item 1"]],
              },
            ],
          },
        } as never;
      }
      if (url.includes("/storage/explorer")) {
        return { data: { folders: [], files: [], breadcrumbs: [] } } as never;
      }
      return { data: [] } as never;
    });

    render(<ConversaInboxView />);

    await waitFor(() => {
      expect(screen.getByText("contrato.pdf")).toBeInTheDocument();
      expect(screen.getByText("planilha.xlsx")).toBeInTheDocument();
    });

    // Botões inline antigos não existem nas bolhas
    expect(screen.queryByRole("button", { name: /^Abrir$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Baixar$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Encaminhar$/ })).toBeNull();

    // Menu de seta da bolha do PDF oferece Baixar, Encaminhar e Arquivos
    const bubbleMenus = screen.getAllByTestId("chat-bubble-menu-btn");
    expect(bubbleMenus[0]).toHaveAttribute("data-surface", "media");
    await user.click(bubbleMenus[0]);
    expect(screen.getByTestId("chat-bubble-download-action")).toBeInTheDocument();
    expect(screen.getByTestId("chat-bubble-forward-action")).toBeInTheDocument();
    expect(screen.getByTestId("chat-bubble-storage-action")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });

    // Clique no cartão PDF abre visualizador modal interno contínuo via pdfjs-dist
    await user.click(screen.getByText("contrato.pdf"));
    await waitFor(() => {
      expect(screen.getByTestId("chat-pdf-viewer-pages")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("chat-pdf-viewer-iframe")).toBeNull();
    expect(screen.getByTestId("chat-pdf-page-1")).toBeInTheDocument();
    expect(screen.getByTestId("chat-pdf-page-3")).toBeInTheDocument();
    expect(screen.getByTestId("chat-pdf-page-indicator")).toHaveTextContent("Página 1 de 3");
    expect(fetchMock).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /^Abrir$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Baixar$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Encaminhar$/ })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByTestId("chat-pdf-viewer-pages")).toBeNull();
    });
    expect(mockPdfDestroy).toHaveBeenCalled();

    // Clique no cartão XLSX abre Estúdio de Arquivos (/storage/by-code/ARQ-0100)
    await user.click(screen.getByText("planilha.xlsx"));
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/storage/by-code/ARQ-0100`
      );
    });
  });
});
