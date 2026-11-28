import React, { useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaContactsView } from "@/features/conversa_contacts/ConversaContactsView";
import { ConversaThreadAuditView } from "@/features/conversa_conversas/ConversaThreadAuditView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import {
  applySeamlessAutoGrow,
  ChatMessageComposer,
} from "@/features/conversa_inbox/components/ChatMessageComposer";
import {
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  resolveAppBySlug,
  resolveFeatureBySlug,
} from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-perf-1",
  name: "Workspace Performance",
  slug: "ws-perf",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();
const mockRouterState = {
  pathname: "/crm/inbox",
  search: "",
  segments: ["crm", "inbox"],
};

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
    pathname: mockRouterState.pathname,
    search: mockRouterState.search,
    segments: mockRouterState.segments,
    navigate: mockNavigate,
  }),
}));

describe("Tarefas #141 & #142 — Vínculo Contato <-> Pessoa + Performance 60fps de Digitação", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockRouterState.pathname = "/crm/inbox";
    mockRouterState.search = "";
    mockRouterState.segments = ["crm", "inbox"];
  });

  it("isola a digitação no ChatMessageComposer (0 re-renders na timeline irmã), preserva rascunhos A <-> B e diferencia Enter vs Shift+Enter", async () => {
    const user = userEvent.setup();
    const siblingRenderSpy = vi.fn();
    const onSend = vi.fn(async () => true);
    const noop = vi.fn();

    const MemoSiblingTimeline = React.memo(() => {
      siblingRenderSpy();
      return <div data-testid="memo-timeline">Timeline Estável</div>;
    });

    const Harness: React.FC = () => {
      const [entityKey, setEntityKey] = useState("thread-A");
      return (
        <div>
          <button type="button" onClick={() => setEntityKey("thread-A")}>
            Ir para A
          </button>
          <button type="button" onClick={() => setEntityKey("thread-B")}>
            Ir para B
          </button>
          <MemoSiblingTimeline />
          <ChatMessageComposer
            entityKey={entityKey}
            sending={false}
            hasPendingAttachment={false}
            placeholder="Digite sua mensagem..."
            onSend={onSend}
            onOpenLocalFilePicker={noop}
            onOpenStoragePicker={noop}
          />
        </div>
      );
    };

    render(<Harness />);
    expect(siblingRenderSpy).toHaveBeenCalledTimes(1);

    const textarea = screen.getByRole("textbox", { name: "Mensagem" }) as HTMLTextAreaElement;
    await user.type(textarea, "Olá equipe, tudo certo?");

    // Zero re-renderizações na timeline irmã durante 23 teclas digitadas!
    expect(siblingRenderSpy).toHaveBeenCalledTimes(1);
    expect(textarea.value).toBe("Olá equipe, tudo certo?");

    // Alterna para thread-B, digita outro rascunho e volta para thread-A -> preserva ambos!
    await user.click(screen.getByRole("button", { name: "Ir para B" }));
    expect(textarea.value).toBe("");
    await user.type(textarea, "Rascunho conversa B");
    expect(textarea.value).toBe("Rascunho conversa B");

    await user.click(screen.getByRole("button", { name: "Ir para A" }));
    expect(textarea.value).toBe("Olá equipe, tudo certo?");

    // Shift+Enter insere quebra de linha sem disparar onSend
    await user.type(textarea, "{Shift>}{Enter}{/Shift}Segunda linha");
    expect(onSend).not.toHaveBeenCalled();
    expect(textarea.value).toContain("\nSegunda linha");

    // Enter simples envia e limpa o rascunho da conversa A
    await user.type(textarea, "{Enter}");
    await waitFor(() => {
      expect(onSend).toHaveBeenCalledWith("Olá equipe, tudo certo?\nSegunda linha");
    });
    expect(textarea.value).toBe("");
  });

  it("limita o DOM inicial da Caixa de Entrada às últimas 80 mensagens, expande sob demanda e exibe a 2ª linha de Pessoa apenas no Header e na Ficha (nunca na sub-sidebar)", async () => {
    const user = userEvent.setup();

    const all150Messages = Array.from({ length: 150 }, (_, idx) => {
      const n = idx + 1;
      return {
        id: `msg-${n}`,
        thread_id: "th-150",
        direction: (n % 2 === 0 ? "outbound" : "inbound") as "inbound" | "outbound",
        sender_type: "contact",
        message_type: "text",
        body: `Mensagem histórica número #${n}`,
        status: "delivered",
        created_at: new Date(Date.UTC(2026, 10, 18, 12, 0, n)).toISOString(),
      };
    });

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-150",
              workspace_id: mockWs.id,
              contact_id: "ct-linked-1",
              contact_name: "João Compras Norte",
              contact_wa_identity: "5599988887777@s.whatsapp.net",
              contact_phone: "5599988887777",
              contact_person_id: "person-1",
              contact_person_name: "DISTRIBUIDORA NORTE LTDA",
              channel: "whatsapp",
              status: "open",
              unread_count: 1,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-18T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-150/messages")) {
        return { data: all150Messages };
      }
      if (url.includes("/conversa/contacts/ct-linked-1")) {
        return {
          data: {
            id: "ct-linked-1",
            name: "João Compras Norte",
            name_source: "manual",
            phone: "5599988887777",
            wa_identity: "5599988887777@s.whatsapp.net",
            channel: "whatsapp",
            person_id: "person-1",
            person_name: "DISTRIBUIDORA NORTE LTDA",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    // Mensagem #150 (recente) aparece imediatamente; #1 (antiga) NÃO está montada no DOM inicial
    expect(await screen.findByText("Mensagem histórica número #150")).toBeTruthy();
    expect(screen.queryByText("Mensagem histórica número #1")).toBeNull();

    // 2ª linha com nome da Pessoa aparece no Header do chat ativo, mas NÃO na sub-sidebar esquerda!
    const headerPersonLine = await screen.findByTestId("inbox-header-person-name");
    expect(headerPersonLine.textContent).toBe("DISTRIBUIDORA NORTE LTDA");

    const leftSidebar = screen.getByLabelText("Sub-sidebar de conversas com contatos");
    expect(within(leftSidebar).queryByText("DISTRIBUIDORA NORTE LTDA")).toBeNull();

    // Abre o drawer Ficha e confirma a 2ª linha suave abaixo do nome do Contato
    await user.click(
      screen.getByRole("button", { name: "Abrir Ficha de João Compras Norte" })
    );
    const fichaPersonLine = await screen.findByTestId("inbox-ficha-person-name");
    expect(fichaPersonLine.textContent).toBe("DISTRIBUIDORA NORTE LTDA");

    // Clica em "Carregar mensagens anteriores" e valida que #1 passa a existir no DOM
    const loadOlderBtn = screen.getByRole("button", {
      name: /Carregar mensagens anteriores/i,
    });
    await user.click(loadOlderBtn);
    expect(await screen.findByText("Mensagem histórica número #1")).toBeTruthy();
  });

  it("registra /pes/contatos no App Pessoas e exibe 2ª linha suave + ação 'Vincular a Pessoa' no Kebab de /crm/contatos", async () => {
    const user = userEvent.setup();

    // 1. Verifica registro de /pes/contatos no App Pessoas
    const features = getRegisteredFeatures();
    const apps = getRegisteredApps(features);
    const pessoasApp = resolveAppBySlug("pes", apps);
    const sidebarIds = (pessoasApp?.features || [])
      .filter((f) => f.showInSidebar !== false)
      .map((f) => f.id);

    expect(sidebarIds).toContain("pessoas_contatos");
    const colabIdx = sidebarIds.indexOf("pessoas_colaboradores");
    const contatosIdx = sidebarIds.indexOf("pessoas_contatos");
    const membersIdx = sidebarIds.indexOf("members");
    expect(contatosIdx).toBeGreaterThan(colabIdx);
    expect(membersIdx).toBeGreaterThan(contatosIdx);

    const contatosFeat = resolveFeatureBySlug("contatos", features, "pessoas");
    expect(contatosFeat?.id).toBe("pessoas_contatos");
    expect(getFeatureBasePath(contatosFeat!)).toBe("/pes/contatos");

    // 2. Verifica grid e Kebab em /crm/contatos
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/contacts")) {
        return {
          data: [
            {
              id: "ct-grid-1",
              workspace_id: mockWs.id,
              channel: "whatsapp",
              wa_identity: "559991112222@s.whatsapp.net",
              phone: "559991112222",
              name: "Carlos Perfil WhatsApp",
              name_source: "manual",
              source: "organic",
              person_id: "person-99",
              person_name: "CARLOS FERRAGENS LTDA",
              person_code: 109,
              ficha: {},
              updated_at: "2026-11-18T11:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/pessoas/items")) {
        throw new Error("GET /pessoas/items não existe (405) — use /pessoas/list");
      }
      if (url.includes("/pessoas/list")) {
        return {
          data: [
            {
              id: "person-99",
              code: 109,
              name: "CARLOS FERRAGENS LTDA",
              profile_name: "Carlos Perfil WhatsApp",
              person_type: "PJ",
              doc_num: "11222333000144",
              status: "active",
              is_contact: true,
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaContactsView />);

    expect(await screen.findByText("Carlos Perfil WhatsApp")).toBeTruthy();
    expect(screen.getByText("CARLOS FERRAGENS LTDA")).toBeTruthy();

    // Abre o Kebab de Ações e aciona "Vincular a Pessoa" -> abre o Modal unificado
    const kebabBtn = screen.getByRole("button", {
      name: "Ações de Carlos Perfil WhatsApp",
    });
    await user.click(kebabBtn);

    const linkMenuItem = await screen.findByRole("button", {
      name: /Vincular a Pessoa/i,
    });
    await user.click(linkMenuItem);

    expect(
      await screen.findByText("Editar Contato & Vínculo com Pessoa")
    ).toBeTruthy();
    expect(
      (await screen.findAllByText(/#109 — CARLOS FERRAGENS LTDA/i)).length
    ).toBeGreaterThan(0);
    expect(
      screen.getByRole("textbox", {
        name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
      })
    ).toBeTruthy();
  });

  it("expande a caixa de texto sem barra/setinhas de scroll (overflow-hidden) e abre o palco estilo WhatsApp Web com miniatura real de imagem, múltiplos anexos e Ctrl+V (#143)", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-attach-1",
              workspace_id: mockWs.id,
              contact_id: "ct-attach-1",
              contact_name: "Ana Compras",
              contact_wa_identity: "5599988881111@s.whatsapp.net",
              contact_phone: "5599988881111",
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
      if (url.includes("/conversa/contacts/ct-attach-1")) {
        return {
          data: {
            id: "ct-attach-1",
            name: "Ana Compras",
            name_source: "manual",
            phone: "5599988881111",
            wa_identity: "5599988881111@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { id: "sent-1" },
    } as any);

    render(<ConversaInboxView />);

    const msgTextarea = (await screen.findByRole("textbox", {
      name: "Mensagem",
    })) as HTMLTextAreaElement;

    // Garante ausência de barra/setinhas de scroll e crescimento livre linha a linha
    expect(msgTextarea.className).toContain("overflow-hidden");
    expect(msgTextarea.className).toContain("[scrollbar-width:none]");
    expect(msgTextarea.className).not.toContain("max-h-[120px]");

    Object.defineProperty(msgTextarea, "scrollHeight", {
      value: 196,
      configurable: true,
    });
    applySeamlessAutoGrow(msgTextarea);
    expect(msgTextarea.style.height).toBe("196px");
    expect(msgTextarea.style.overflowY).toBe("hidden");

    // Digita rascunho e cola imagem via Ctrl+V -> transfere texto para a legenda e abre miniatura real!
    await user.type(msgTextarea, "Segue foto do equipamento");
    const pngFile = new File(["fake-png-bytes"], "equipamento.png", {
      type: "image/png",
    });

    fireEvent.paste(msgTextarea, {
      clipboardData: {
        items: [
          {
            kind: "file",
            type: "image/png",
            getAsFile: () => pngFile,
          },
        ],
        files: [pngFile],
      },
    });

    const stage = await screen.findByTestId("chat-attachment-preview-stage");
    expect(stage).toBeTruthy();

    const stageImg = await screen.findByTestId("attachment-stage-image");
    expect(stageImg.getAttribute("src")).toContain("data:image/png;base64,");

    const captionTextarea = screen.getByRole("textbox", {
      name: "Legenda do anexo",
    }) as HTMLTextAreaElement;
    expect(captionTextarea.value).toBe("Segue foto do equipamento");
    expect(captionTextarea.className).toContain("[scrollbar-width:none]");

    // Adiciona um 2º arquivo pelo input file (múltiplos anexos na tira inferior)
    const pdfFile = new File(["%PDF-1.4"], "orcamento.pdf", {
      type: "application/pdf",
    });
    const fileInput = screen.getByLabelText("Selecionar arquivo para envio");
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });

    expect(await screen.findByTestId("attachment-stage-document")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enviar (2)" })).toBeTruthy();

    // Envia os 2 anexos sequencialmente e fecha o palco
    await user.click(screen.getByRole("button", { name: "Enviar (2)" }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(2);
    });
    expect(postSpy.mock.calls[0][1]).toMatchObject({
      body: "Segue foto do equipamento",
      message_type: "image",
      media_filename: "equipamento.png",
    });
    expect(postSpy.mock.calls[1][1]).toMatchObject({
      body: "",
      message_type: "document",
      media_filename: "orcamento.pdf",
    });

    await waitFor(() => {
      expect(screen.queryByTestId("chat-attachment-preview-stage")).toBeNull();
    });
  });

  it("exibe CNV-XXXX e botão Abrir em Tela Cheia no Drawer Ficha (sem target=_blank) e renderiza /crm/conversas/CNV-8F2A para auditoria (#144, 2U7-PMW)", async () => {
    const user = userEvent.setup();

    // 1. Confirma que conversa_conversas está registrada em /crm/conversas sem poluir a sidebar
    const features = getRegisteredFeatures();
    const auditFeat = resolveFeatureBySlug("conversas", features, "conversa");
    expect(auditFeat?.id).toBe("conversa_conversas");
    expect(auditFeat?.showInSidebar).toBe(false);
    expect(getFeatureBasePath(auditFeat!)).toBe("/crm/conversas");

    // 2. Na Caixa de Entrada (/crm/inbox): CNV-8F2A visível, botão Abrir em Tela Cheia sem target=_blank
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/by-ref/CNV-8F2A")) {
        return {
          data: {
            id: "th-audit-8f2a",
            code: "CNV-8F2A",
            workspace_id: mockWs.id,
            contact_id: "ct-audit-1",
            contact_name: "Eng. Roberto Horizonte",
            contact_person_id: "person-77",
            contact_person_name: "CONSTRUTORA HORIZONTE S.A.",
            contact_person_code: 77,
            contact_wa_identity: "5599977776666@s.whatsapp.net",
            contact_phone: "5599977776666",
            channel: "whatsapp",
            status: "open",
            unread_count: 0,
            is_test: false,
            ai_paused: false,
            window_open: true,
            started_at: "2026-11-18T09:15:30Z",
            closed_at: null,
            messages_count: 2,
          },
        };
      }
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-audit-8f2a",
              code: "CNV-8F2A",
              workspace_id: mockWs.id,
              contact_id: "ct-audit-1",
              contact_name: "Eng. Roberto Horizonte",
              contact_person_id: "person-77",
              contact_person_name: "CONSTRUTORA HORIZONTE S.A.",
              contact_person_code: 77,
              contact_wa_identity: "5599977776666@s.whatsapp.net",
              contact_phone: "5599977776666",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-18T09:15:30Z",
              closed_at: null,
              messages_count: 2,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-audit-8f2a/messages")) {
        return {
          data: [
            {
              id: "m-aud-1",
              thread_id: "th-audit-8f2a",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Eng. Roberto Horizonte",
              message_type: "text",
              body: "Solicito proposta assinada para auditoria.",
              status: "delivered",
              created_at: "2026-11-18T09:15:30Z",
            },
            {
              id: "m-aud-2",
              thread_id: "th-audit-8f2a",
              direction: "outbound",
              sender_type: "agent",
              sender_name: "Operador Comercial",
              message_type: "document",
              body: "proposta_horizonte.pdf",
              media_url: "/api/v1/storage/files/f-1/download",
              media_mime_type: "application/pdf",
              stored_file_id: "f-1",
              stored_file_code: "ARQ-9C10",
              status: "sent",
              created_at: "2026-11-18T09:18:45Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-audit-1")) {
        return {
          data: {
            id: "ct-audit-1",
            name: "Eng. Roberto Horizonte",
            name_source: "manual",
            phone: "5599977776666",
            wa_identity: "5599977776666@s.whatsapp.net",
            channel: "whatsapp",
            person_id: "person-77",
            person_name: "CONSTRUTORA HORIZONTE S.A.",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    const { unmount } = render(<ConversaInboxView />);

    expect(
      await screen.findByText("Solicito proposta assinada para auditoria.")
    ).toBeTruthy();
    expect(screen.getAllByText("CNV-8F2A").length).toBeGreaterThanOrEqual(2);

    // Abre o Drawer Ficha e confirma limpeza + card Conversa Atual com botão Abrir em Tela Cheia
    await user.click(
      screen.getByRole("button", { name: "Abrir Ficha de Eng. Roberto Horizonte" })
    );

    const fichaCode = await screen.findByTestId("inbox-ficha-thread-code");
    expect(fichaCode.textContent).toBe("CNV-8F2A");

    const fullscreenBtn = screen.getByTestId("inbox-ficha-fullscreen-btn");
    expect(fullscreenBtn.tagName).toBe("BUTTON");
    expect(fullscreenBtn.getAttribute("target")).toBeNull();
    expect(fullscreenBtn.textContent).toContain("Abrir em Tela Cheia");

    expect(screen.queryByText(/Adicionar \/ Atualizar Atributo/i)).toBeNull();
    expect(screen.queryByText(/Enriquecer via BrasilAPI/i)).toBeNull();

    // Clica para abrir o Modal de Tela Cheia na mesma aba (sem alterar URL)
    await user.click(fullscreenBtn);
    const modalDialog = await screen.findByRole("dialog");
    expect(await within(modalDialog).findByTestId("audit-thread-code")).toHaveTextContent(
      "CNV-8F2A"
    );
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(
      within(modalDialog).queryByRole("button", { name: "Abrir na Caixa de Entrada" })
    ).toBeNull();

    // Fecha via Esc e verifica desmontagem do modal
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    unmount();

    // 3. Renderiza a rota direta /crm/conversas/CNV-8F2A no mesmo Modal de Tela Cheia
    mockRouterState.pathname = "/crm/conversas/CNV-8F2A";
    mockRouterState.segments = ["crm", "conversas", "CNV-8F2A"];

    render(<ConversaThreadAuditView />);

    const auditCode = await screen.findByTestId("audit-thread-code");
    expect(auditCode.textContent).toBe("CNV-8F2A");
    expect(screen.getByText(/#77 · CONSTRUTORA HORIZONTE S\.A\./)).toBeTruthy();
    expect(
      screen.getAllByText("Solicito proposta assinada para auditoria.").length
    ).toBeGreaterThanOrEqual(1);

    // Alterna para a aba Mídias & Arquivos (1) e confere o código ARQ-9C10
    await user.click(screen.getByRole("tab", { name: /Mídias & Arquivos \(1\)/i }));
    expect(await screen.findByText("ARQ-9C10")).toBeTruthy();
    expect(screen.getByText("proposta_horizonte.pdf")).toBeTruthy();
  });
});
