import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  extractFilenameFromMediaUrl,
  resolveChatDocumentMeta,
} from "@/components/ui/chat-gallery-modal";
import {
  ChatImageMosaic,
  groupTimelineMessages,
  type ChatMosaicCandidateMessage,
} from "@/components/ui/chat-media-mosaic";
import { getMessageLocalDayKey } from "@/features/conversa_inbox/components/ChatDateDivider";
import {
  inferMimeTypeFromFilename,
  readFilesToAttachments,
} from "@/features/conversa_inbox/components/ChatAttachmentPreviewStage";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-mosaic-1",
  name: "Workspace Mosaic",
  slug: "ws-mosaic",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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

describe("Tarefa #152 — Separação Nome × Legenda de Anexos e Ladrilho WhatsApp Web", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("separa estritamente nome real do arquivo e legenda mesmo com URL /download", () => {
    const dlUrl = "/api/v1/storage/files/11111111-1111-1111-1111-111111111111/download";
    expect(extractFilenameFromMediaUrl(dlUrl)).toBeNull();

    const docWithCaption = resolveChatDocumentMeta(
      "Segue orçamento aprovado",
      dlUrl,
      "application/pdf",
      "orcamento_obra.pdf",
      "Segue orçamento aprovado"
    );
    expect(docWithCaption.displayTitle).toBe("orcamento_obra.pdf");
    expect(docWithCaption.caption).toBe("Segue orçamento aprovado");
    expect(docWithCaption.ext).toBe("PDF");

    const docWithoutCaption = resolveChatDocumentMeta(
      "cronograma.xlsx",
      dlUrl,
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "cronograma.xlsx",
      null
    );
    expect(docWithoutCaption.displayTitle).toBe("cronograma.xlsx");
    expect(docWithoutCaption.caption).toBeNull();
    expect(docWithoutCaption.ext).toBe("XLSX");
  });

  it("agrupa imagens em ladrilho 2/3/4/5+ com +N e mantém texto avulso separado", () => {
    const msgs: ChatMosaicCandidateMessage[] = [
      {
        id: "img-1",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "image",
        body: "Fotos da concretagem",
        caption: "Fotos da concretagem",
        album_id: "alb-1",
        media_url: "/api/v1/storage/files/00000000-0000-0000-0000-000000000001/download",
        created_at: "2026-11-18T12:00:00Z",
      },
      {
        id: "img-2",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "image",
        body: "Fotos da concretagem",
        caption: "Fotos da concretagem",
        album_id: "alb-1",
        media_url: "/api/v1/storage/files/00000000-0000-0000-0000-000000000002/download",
        created_at: "2026-11-18T12:00:01Z",
      },
      {
        id: "img-3",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "image",
        body: "Fotos da concretagem",
        caption: "Fotos da concretagem",
        album_id: "alb-1",
        media_url: "/api/v1/storage/files/00000000-0000-0000-0000-000000000003/download",
        created_at: "2026-11-18T12:00:02Z",
      },
      {
        id: "img-4",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "image",
        body: "Fotos da concretagem",
        caption: "Fotos da concretagem",
        album_id: "alb-1",
        media_url: "/api/v1/storage/files/00000000-0000-0000-0000-000000000004/download",
        created_at: "2026-11-18T12:00:03Z",
      },
      {
        id: "img-5",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "image",
        body: "Fotos da concretagem",
        caption: "Fotos da concretagem",
        album_id: "alb-1",
        media_url: "/api/v1/storage/files/00000000-0000-0000-0000-000000000005/download",
        created_at: "2026-11-18T12:00:04Z",
      },
      {
        id: "txt-1",
        direction: "inbound",
        sender_name: "Cliente",
        message_type: "text",
        body: "Conferir bloco B",
        created_at: "2026-11-18T12:00:05Z",
      },
    ];

    const groups = groupTimelineMessages(msgs, getMessageLocalDayKey);
    expect(groups).toHaveLength(2);
    expect(groups[0].kind).toBe("image_album");
    if (groups[0].kind === "image_album") {
      expect(groups[0].messages).toHaveLength(5);
      expect(groups[0].sharedCaption).toBe("Fotos da concretagem");
    }
    expect(groups[1].kind).toBe("single");

    const onSelect = vi.fn();
    render(
      <ChatImageMosaic
        items={msgs.slice(0, 5).map((m, idx) => ({
          id: m.id,
          mediaUrl: m.media_url!,
          alt: `Foto ${idx + 1}`,
        }))}
        onSelectMessage={onSelect}
      />
    );

    expect(screen.getByText("+2")).toBeTruthy();
    const tiles = screen.getAllByRole("button");
    expect(tiles).toHaveLength(4);
    fireEvent.click(tiles[2]);
    expect(onSelect).toHaveBeenCalledWith("img-3");
  });

  it("renderiza em /crm/inbox nome real do documento separado da legenda e abre Lightbox no índice do ladrilho clicado", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-mos-1",
              code: "CNV-MOS1",
              workspace_id: mockWs.id,
              contact_id: "ct-mos-1",
              contact_name: "Construtora Horizonte",
              contact_wa_identity: "5594922223333@s.whatsapp.net",
              contact_phone: "5594922223333",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-18T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-mos-1/messages")) {
        return {
          data: [
            {
              id: "doc-msg-1",
              thread_id: "th-mos-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Mauricio",
              message_type: "document",
              body: "Segue orçamento assinado",
              caption: "Segue orçamento assinado",
              media_filename: "orcamento_obra.pdf",
              media_mime_type: "application/pdf",
              media_url: "/api/v1/storage/files/11111111-1111-1111-1111-111111111111/download",
              stored_file_id: "11111111-1111-1111-1111-111111111111",
              stored_file_code: "ARQ-0010",
              status: "sent",
              created_at: "2026-11-18T10:05:00Z",
            },
            {
              id: "alb-msg-1",
              thread_id: "th-mos-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Construtora Horizonte",
              message_type: "image",
              body: "Vistoria cobertura",
              caption: "Vistoria cobertura",
              album_id: "ALB-INBOX-1",
              media_filename: "foto_01.jpg",
              media_url: "/api/v1/storage/files/22222222-2222-2222-2222-222222222221/download",
              stored_file_id: "22222222-2222-2222-2222-222222222221",
              stored_file_code: "ARQ-0011",
              status: "delivered",
              created_at: "2026-11-18T10:10:00Z",
            },
            {
              id: "alb-msg-2",
              thread_id: "th-mos-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Construtora Horizonte",
              message_type: "image",
              body: "Vistoria cobertura",
              caption: "Vistoria cobertura",
              album_id: "ALB-INBOX-1",
              media_filename: "foto_02.jpg",
              media_url: "/api/v1/storage/files/22222222-2222-2222-2222-222222222222/download",
              stored_file_id: "22222222-2222-2222-2222-222222222222",
              stored_file_code: "ARQ-0012",
              status: "delivered",
              created_at: "2026-11-18T10:10:02Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-mos-1")) {
        return {
          data: {
            id: "ct-mos-1",
            name: "Construtora Horizonte",
            name_source: "manual",
            phone: "5594922223333",
            wa_identity: "5594922223333@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    expect(await screen.findByText("orcamento_obra.pdf")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Gerenciar Canais" })).toBeNull();
    expect(screen.getByText("PDF")).toBeTruthy();
    expect(screen.getByRole("button", { name: "ARQ-0010" })).toBeTruthy();
    expect(screen.getByText("Segue orçamento assinado")).toBeTruthy();

    // Legenda do álbum exibida exatamente 1 vez abaixo do ladrilho
    expect(screen.getAllByText("Vistoria cobertura")).toHaveLength(1);

    const albumGroup = screen.getByRole("group", { name: "Álbum com 2 imagens" });
    expect(albumGroup).toBeTruthy();
    const secondTile = screen.getByRole("button", {
      name: "Ampliar imagem 2 de 2 na Galeria (Lightbox)",
    });
    fireEvent.click(secondTile);

    // Lightbox abre limpo por padrão (sidebar lateral oculta), exibindo Detalhes ao clicar no botão
    expect(screen.queryByTestId("lightbox-details-sidebar")).toBeNull();
    fireEvent.click(
      await screen.findByRole("button", { name: "Alternar painel lateral de detalhes" })
    );
    expect(await screen.findByDisplayValue("Vistoria cobertura")).toBeTruthy();
  });

  it("infere MIME real por extensão em readFilesToAttachments quando file.type vem vazio ou octet-stream (#182)", async () => {
    expect(inferMimeTypeFromFilename("contrato.pdf", "")).toBe("application/pdf");
    expect(
      inferMimeTypeFromFilename("medicao.xlsx", "application/octet-stream")
    ).toBe(
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    );
    expect(inferMimeTypeFromFilename("planta.dwg", null)).toBe("application/acad");

    const pdfFile = new File([new Uint8Array([37, 80, 68, 70, 45])], "orcamento.pdf", {
      type: "",
    });
    const xlsxFile = new File([new Uint8Array([80, 75, 3, 4])], "medicao.xlsx", {
      type: "application/octet-stream",
    });
    const dwgFile = new File([new Uint8Array([65, 67, 49, 48])], "planta.dwg", {
      type: "",
    });

    const { items, rejected } = await readFilesToAttachments([pdfFile, xlsxFile, dwgFile]);
    expect(rejected).toHaveLength(0);
    expect(items).toHaveLength(3);
    expect(items[0]).toMatchObject({
      name: "orcamento.pdf",
      mediaType: "document",
      mimeType: "application/pdf",
    });
    expect(items[1]).toMatchObject({
      name: "medicao.xlsx",
      mediaType: "document",
      mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    expect(items[2]).toMatchObject({
      name: "planta.dwg",
      mediaType: "document",
      mimeType: "application/acad",
    });
  });
});
