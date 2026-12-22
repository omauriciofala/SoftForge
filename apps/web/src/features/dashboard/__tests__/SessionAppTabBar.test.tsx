import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SessionAppTab } from "@/core/router";
import {
  CONVERSA_UNREAD_CHANGED_EVENT,
  SessionAppTabBar,
  WEBMAIL_UNREAD_CHANGED_EVENT,
} from "@/features/dashboard/SessionAppTabBar";
import {
  ShellDrawerProvider,
  useRegisterShellDrawer,
} from "@/components/ui/shell-drawer-context";
import { DEV_TASKS_CHANGED_EVENT } from "@/features/dashboard/agentWorkingTasks";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const SESSION_TABS_FIXTURE: SessionAppTab[] = [
  { app_id: "conversa", last_path: "/crm/inbox" },
  { app_id: "financas", last_path: "/fin/fluxo" },
];

describe("SessionAppTabBar (ZONA 2.2) — Menu dinâmico com X no hover e contador em Conversa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza menu dinâmico de altura total com destaque inferior na aba ativa e X exclusivo no hover sem mover vizinhas", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const onNavigate = vi.fn();
    const onCloseTab = vi.fn();

    render(
      <SessionAppTabBar
        sessionTabs={SESSION_TABS_FIXTURE}
        activeAppId="financas"
        workspaceId="ws-tab-1"
        hasConversaInboxFeature
        hasConversaGroupsFeature
        onNavigate={onNavigate}
        onCloseTab={onCloseTab}
      />
    );

    const tablist = screen.getByRole("tablist");
    expect(tablist.className).toContain("h-[38px]");
    expect(tablist.className).toContain("px-2");
    expect(tablist.className).not.toContain("h-12");

    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);

    const homeTab = tabs[0];
    const conversaTab = tabs[1];
    const financasTab = tabs[2];

    // Itens em altura total (h-full), compactos, alinhados à esquerda com divisores verticais sutis
    expect(homeTab.className).toContain("h-full");
    expect(homeTab.className).toContain("bg-transparent");
    expect(homeTab.className).toContain("text-muted-foreground");
    expect(homeTab.className).toContain("px-2.5");
    expect(homeTab.className).toContain("gap-1.5");
    expect(homeTab.className).toContain("justify-start");
    expect(homeTab.className).toContain("text-left");
    expect(homeTab.className).toContain("border-r");
    expect(homeTab.className).not.toContain("rounded-md border");

    expect(conversaTab.className).toContain("h-full");
    expect(conversaTab.className).toContain("bg-transparent");
    expect(conversaTab.className).toContain("pl-2.5");
    expect(conversaTab.className).toContain("pr-1.5");
    expect(conversaTab.className).toContain("gap-1.5");
    expect(conversaTab.className).toContain("justify-start");
    expect(conversaTab.className).toContain("text-left");
    expect(conversaTab.className).toContain("border-r");
    expect(conversaTab.getAttribute("aria-selected")).toBe("false");

    // Aba ativa: fundo bg-card, texto escuro negrito, borda inferior 2px bg-primary e ícone text-primary
    expect(financasTab.getAttribute("aria-selected")).toBe("true");
    expect(financasTab.className).toContain("bg-card");
    expect(financasTab.className).toContain("text-foreground");
    expect(financasTab.className).toContain("font-semibold");
    expect(financasTab.className).toContain("after:h-[2px]");
    expect(financasTab.className).toContain("after:bg-primary");
    const activeSvg = financasTab.querySelector("svg");
    expect(activeSvg?.getAttribute("class")).toContain("text-primary");

    // Home não possui botão fechar; Conversa e Finanças têm posição fixa micro (h-4 w-4) com opacity-0 -> group-hover:opacity-100
    expect(homeTab.querySelector("button")).toBeNull();
    const closeConversaBtn = screen.getByRole("button", { name: "Fechar aba Conversa" });
    const closeFinancasBtn = screen.getByRole("button", { name: "Fechar aba Finanças" });

    expect(closeConversaBtn.className).toContain("opacity-0");
    expect(closeConversaBtn.className).toContain("group-hover:opacity-100");
    expect(closeConversaBtn.className).toContain("h-4 w-4");
    expect(closeFinancasBtn.className).toContain("opacity-0");
    expect(closeFinancasBtn.className).toContain("group-hover:opacity-100");

    // Clicar no X aciona onCloseTab sem disparar onNavigate
    fireEvent.click(closeConversaBtn);
    expect(onCloseTab).toHaveBeenCalledTimes(1);
    expect(onCloseTab.mock.calls[0][0]).toBe("conversa");
    expect(onNavigate).not.toHaveBeenCalled();

    // Clicar na aba navega normalmente
    fireEvent.click(homeTab);
    expect(onNavigate).toHaveBeenCalledWith("/home/inicio");
  });

  it("exibe contador discreto na aba Conversa (1:1 abertas + grupos monitorados não lidos) e atualiza em tempo real via evento", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            { id: "t-1", status: "open", closed_at: null, unread_count: 4 },
            { id: "t-2", status: "open", closed_at: null, unread_count: 1 },
            { id: "t-3", status: "open", closed_at: null, unread_count: 0 },
            { id: "t-4", status: "closed", closed_at: "2026-11-20T10:00:00Z", unread_count: 2 },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            { id: "g-1", is_monitored: true, unread_count: 3 },
            { id: "g-2", is_monitored: true, unread_count: 0 },
            // Grupo arquivado não deve entrar na soma
            { id: "g-3", is_monitored: false, unread_count: 5 },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    render(
      <SessionAppTabBar
        sessionTabs={SESSION_TABS_FIXTURE}
        activeAppId="financas"
        workspaceId="ws-tab-2"
        hasConversaInboxFeature
        hasConversaGroupsFeature
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
      />
    );

    // 2 threads abertas não lidas + 1 grupo monitorado não lido = 3
    const counter = await screen.findByTestId("session-tab-conversa-unread", {}, { timeout: 4000 });
    expect(counter.textContent).toBe("3");
    expect(counter.className).toContain("bg-muted");
    expect(counter.className).toContain("text-muted-foreground");

    // Atualização instantânea via evento customizado (ex.: operou marcou 1 thread como lida)
    act(() => {
      window.dispatchEvent(
        new CustomEvent(CONVERSA_UNREAD_CHANGED_EVENT, {
          detail: { workspaceId: "ws-tab-2", inboxUnread: 1 },
        })
      );
    });
    expect(screen.getByTestId("session-tab-conversa-unread").textContent).toBe("2");

    // Quando zera inbox e grupos, oculta o contador completamente
    act(() => {
      window.dispatchEvent(
        new CustomEvent(CONVERSA_UNREAD_CHANGED_EVENT, {
          detail: { workspaceId: "ws-tab-2", inboxUnread: 0, groupsUnread: 0 },
        })
      );
    });
    await waitFor(
      () => {
        expect(screen.queryByTestId("session-tab-conversa-unread")).toBeNull();
      },
      { timeout: 4000 }
    );
  });

  it("exibe contador discreto na aba Agêntico (Plano + Execução + Homologação), atualiza via evento e oculta quando zerado", async () => {
    let countsPayload = {
      interview: 2,
      planned: 3,
      in_progress: 1,
      review: 2,
      completed: 8,
      blocked: 1,
      attention_total: 6,
      total: 17,
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/dev-tasks/counts")) {
        return { data: countsPayload } as never;
      }
      return { data: [] } as never;
    });

    const tabsWithAgentico: SessionAppTab[] = [
      { app_id: "agentico", last_path: "/ia/tarefas/todas" },
      { app_id: "financas", last_path: "/fin/fluxo" },
    ];

    render(
      <SessionAppTabBar
        sessionTabs={tabsWithAgentico}
        activeAppId="financas"
        workspaceId="ws-tab-agentico"
        hasDevTasksFeature
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
      />
    );

    const counter = await screen.findByTestId(
      "session-tab-agentico-attention",
      {},
      { timeout: 4000 }
    );
    expect(counter.textContent).toBe("6");
    expect(counter.className).toContain("bg-muted");
    expect(counter.className).toContain("text-muted-foreground");
    expect(counter.getAttribute("title")).toBe(
      "6 tarefas em atenção: 3 em Plano, 1 em Execução, 2 em Homologação"
    );

    // Atualiza ao disparar evento softforge:dev-tasks-changed
    countsPayload = {
      ...countsPayload,
      planned: 0,
      in_progress: 1,
      review: 0,
      attention_total: 1,
    };
    act(() => {
      window.dispatchEvent(
        new CustomEvent(DEV_TASKS_CHANGED_EVENT, {
          detail: { workspaceId: "ws-tab-agentico" },
        })
      );
    });

    await waitFor(() => {
      expect(screen.getByTestId("session-tab-agentico-attention").textContent).toBe("1");
    });
    expect(
      screen.getByTestId("session-tab-agentico-attention").getAttribute("title")
    ).toBe("1 tarefa em atenção: 1 em Execução");

    // Quando attention_total zera (mesmo com interview/blocked > 0), oculta contador da aba
    countsPayload = {
      interview: 2,
      planned: 0,
      in_progress: 0,
      review: 0,
      completed: 9,
      blocked: 1,
      attention_total: 0,
      total: 12,
    };
    act(() => {
      window.dispatchEvent(
        new CustomEvent(DEV_TASKS_CHANGED_EVENT, {
          detail: { workspaceId: "ws-tab-agentico" },
        })
      );
    });

    await waitFor(() => {
      expect(screen.queryByTestId("session-tab-agentico-attention")).toBeNull();
    });
  });

  it("exibe contador discreto na aba E-mail (Entrada + Compartilhado), atualiza via evento e oculta quando zerado ou desabilitado", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/webmail/state")) {
        return {
          data: {
            total_unread: 5,
            personal_unread: 3,
            shared_unread: 2,
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const tabsWithEmail: SessionAppTab[] = [
      { app_id: "email", last_path: "/mail/inbox" },
      { app_id: "financas", last_path: "/fin/fluxo" },
    ];

    const { rerender } = render(
      <SessionAppTabBar
        sessionTabs={tabsWithEmail}
        activeAppId="financas"
        workspaceId="ws-tab-email"
        hasWebmailFeature
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
      />
    );

    const counter = await screen.findByTestId(
      "session-tab-email-unread",
      {},
      { timeout: 4000 }
    );
    expect(counter.textContent).toBe("5");
    expect(counter.className).toContain("bg-muted");
    expect(counter.className).toContain("text-muted-foreground");
    expect(counter.getAttribute("title")).toBe(
      "5 e-mails não lidos: 3 em Entrada, 2 em Compartilhado"
    );

    // Atualiza imediatamente ao disparar WEBMAIL_UNREAD_CHANGED_EVENT
    act(() => {
      window.dispatchEvent(
        new CustomEvent(WEBMAIL_UNREAD_CHANGED_EVENT, {
          detail: {
            workspaceId: "ws-tab-email",
            personalUnread: 1,
            sharedUnread: 0,
            totalUnread: 1,
          },
        })
      );
    });

    expect(screen.getByTestId("session-tab-email-unread").textContent).toBe("1");
    expect(
      screen.getByTestId("session-tab-email-unread").getAttribute("title")
    ).toBe("1 e-mail não lido: 1 em Entrada");

    // Oculta completamente quando zerado
    act(() => {
      window.dispatchEvent(
        new CustomEvent(WEBMAIL_UNREAD_CHANGED_EVENT, {
          detail: {
            workspaceId: "ws-tab-email",
            personalUnread: 0,
            sharedUnread: 0,
            totalUnread: 0,
          },
        })
      );
    });

    expect(screen.queryByTestId("session-tab-email-unread")).toBeNull();

    // Não consulta /webmail/state quando hasWebmailFeature está desativado
    const callsBeforeDisabled = getSpy.mock.calls.filter(([u]) =>
      String(u).includes("/webmail/state")
    ).length;

    rerender(
      <SessionAppTabBar
        sessionTabs={tabsWithEmail}
        activeAppId="financas"
        workspaceId="ws-tab-email"
        hasWebmailFeature={false}
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
      />
    );

    expect(screen.queryByTestId("session-tab-email-unread")).toBeNull();
    const callsAfterDisabled = getSpy.mock.calls.filter(([u]) =>
      String(u).includes("/webmail/state")
    ).length;
    expect(callsAfterDisabled).toBe(callsBeforeDisabled);
  });

  it("sempre exibe a Barra de Abas mesmo apenas com Home aberta e renderiza botão hambúrguer fora do tablist com toggle e destaque ativo", () => {
    const onToggleDrawer = vi.fn();

    const { rerender } = render(
      <SessionAppTabBar
        sessionTabs={[]}
        activeAppId="home"
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
        showDrawerButton
        isDrawerOpen={false}
        drawerTitle="Configurar elementos da Home"
        drawerAriaLabel="Configurar elementos da Home"
        onToggleDrawer={onToggleDrawer}
      />
    );

    const bar = screen.getByTestId("session-app-tab-bar");
    expect(bar).toBeInTheDocument();

    const tablist = screen.getByRole("tablist");
    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(1);
    expect(tabs[0]).toHaveTextContent("Home");

    const trigger = screen.getByTestId("tabbar-drawer-trigger");
    expect(trigger).toHaveAttribute("aria-label", "Configurar elementos da Home");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger.className).toContain("border-l");
    expect(trigger.className).toContain("w-10");
    // Fora do container de scroll horizontal das abas
    expect(tablist.contains(trigger)).toBe(false);

    fireEvent.click(trigger);
    expect(onToggleDrawer).toHaveBeenCalledTimes(1);

    rerender(
      <SessionAppTabBar
        sessionTabs={[]}
        activeAppId="home"
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
        showDrawerButton
        isDrawerOpen
        drawerTitle="Configurar elementos da Home"
        drawerAriaLabel="Configurar elementos da Home"
        onToggleDrawer={onToggleDrawer}
      />
    );

    const openTrigger = screen.getByTestId("tabbar-drawer-trigger");
    expect(openTrigger).toHaveAttribute("aria-expanded", "true");
    expect(openTrigger.className).toContain("bg-card");
    expect(openTrigger.className).toContain("text-primary");

    rerender(
      <SessionAppTabBar
        sessionTabs={[]}
        activeAppId="home"
        onNavigate={vi.fn()}
        onCloseTab={vi.fn()}
        showDrawerButton={false}
      />
    );

    expect(screen.queryByTestId("tabbar-drawer-trigger")).toBeNull();
  });

  it("lê estado contextual automaticamente do ShellDrawerProvider", () => {
    const onToggleCustom = vi.fn();
    const PageStub = () => {
      useRegisterShellDrawer({
        allowAllRoles: true,
        title: "Configurações do Módulo Teste",
        ariaLabel: "Configurações do Módulo Teste",
        isCustomDrawerOpen: false,
        onToggleCustomDrawer: onToggleCustom,
      });
      return null;
    };

    render(
      <ShellDrawerProvider workspaceRole="member" pathname="/teste">
        <SessionAppTabBar
          sessionTabs={[]}
          activeAppId="home"
          onNavigate={vi.fn()}
          onCloseTab={vi.fn()}
        />
        <PageStub />
      </ShellDrawerProvider>
    );

    const trigger = screen.getByTestId("tabbar-drawer-trigger");
    expect(trigger).toHaveAttribute("aria-label", "Configurações do Módulo Teste");
    fireEvent.click(trigger);
    expect(onToggleCustom).toHaveBeenCalledTimes(1);
  });
});
