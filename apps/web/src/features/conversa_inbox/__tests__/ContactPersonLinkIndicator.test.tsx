import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaContactsView } from "@/features/conversa_contacts/ConversaContactsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { resolveContactPersonLink } from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-link-ind-1",
  name: "Workspace Indicador",
  slug: "ws-link-ind",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-01T00:00:00Z",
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

describe("ContactPersonLinkIndicator — destaque visual para contatos vinculados a Pessoa/Organização", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockRouterState.pathname = "/crm/inbox";
    mockRouterState.search = "";
    mockRouterState.segments = ["crm", "inbox"];
  });

  it("resolveContactPersonLink distingue sem vínculo, Pessoa, Pessoa+Org e somente Organização", () => {
    expect(resolveContactPersonLink({})).toEqual({
      kind: null,
      tooltip: "",
      avatarRingClass: "",
    });

    const onlyPerson = resolveContactPersonLink({
      personId: "p-1",
      personName: "Maria Silva",
    });
    expect(onlyPerson.kind).toBe("person");
    expect(onlyPerson.tooltip).toBe("Pessoa: Maria Silva");
    expect(onlyPerson.avatarRingClass).toContain("ring-primary/40");

    const personAndOrg = resolveContactPersonLink({
      personId: "p-1",
      personName: "Maria Silva",
      organizationPersonId: "org-1",
      organizationPersonName: "Construtora Alfa",
    });
    expect(personAndOrg.kind).toBe("person");
    expect(personAndOrg.tooltip).toBe("Pessoa: Maria Silva · Org: Construtora Alfa");
    expect(personAndOrg.avatarRingClass).toContain("ring-primary/40");

    const onlyOrg = resolveContactPersonLink({
      organizationPersonId: "org-1",
      organizationPersonName: "Construtora Alfa",
    });
    expect(onlyOrg.kind).toBe("organization");
    expect(onlyOrg.tooltip).toBe("Org: Construtora Alfa");
    expect(onlyOrg.avatarRingClass).toContain("ring-muted-foreground/35");
  });

  it("exibe símbolo e anel no avatar na sub-sidebar, cabeçalho e Ficha de /crm/inbox conforme o vínculo", async () => {
    const user = userEvent.setup();

    const threadsPayload = [
      {
        id: "th-person-1",
        code: "CNV-P100",
        workspace_id: mockWs.id,
        contact_id: "ct-person-1",
        contact_name: "Ana WhatsApp",
        contact_wa_identity: "5511911110001@s.whatsapp.net",
        contact_phone: "5511911110001",
        contact_person_id: "pes-1",
        contact_person_name: "Ana Maria Souza",
        contact_organization_person_id: "org-1",
        contact_organization_person_name: "Alfa Engenharia",
        channel: "whatsapp",
        status: "open",
        unread_count: 1,
        is_test: false,
        ai_paused: false,
        window_open: true,
        started_at: "2026-12-07T10:00:00Z",
        closed_at: null,
      },
      {
        id: "th-org-2",
        code: "CNV-O200",
        workspace_id: mockWs.id,
        contact_id: "ct-org-2",
        contact_name: "Comercial Beta",
        contact_wa_identity: "5511911110002@s.whatsapp.net",
        contact_phone: "5511911110002",
        contact_person_id: null,
        contact_person_name: null,
        contact_organization_person_id: "org-2",
        contact_organization_person_name: "Beta Logística",
        channel: "whatsapp",
        status: "open",
        unread_count: 0,
        is_test: false,
        ai_paused: false,
        window_open: true,
        started_at: "2026-12-07T09:00:00Z",
        closed_at: null,
      },
      {
        id: "th-plain-3",
        code: "CNV-N300",
        workspace_id: mockWs.id,
        contact_id: "ct-plain-3",
        contact_name: "Lead Avulso",
        contact_wa_identity: "5511911110003@s.whatsapp.net",
        contact_phone: "5511911110003",
        contact_person_id: null,
        contact_person_name: null,
        contact_organization_person_id: null,
        contact_organization_person_name: null,
        channel: "whatsapp",
        status: "open",
        unread_count: 0,
        is_test: false,
        ai_paused: false,
        window_open: true,
        started_at: "2026-12-07T08:00:00Z",
        closed_at: null,
      },
    ];

    const contactsById: Record<string, Record<string, unknown>> = {
      "ct-person-1": {
        id: "ct-person-1",
        workspace_id: mockWs.id,
        channel: "whatsapp",
        wa_identity: "5511911110001@s.whatsapp.net",
        phone: "5511911110001",
        name: "Ana WhatsApp",
        name_source: "manual",
        source: "organic",
        person_id: "pes-1",
        person_name: "Ana Maria Souza",
        organization_person_id: "org-1",
        organization_person_name: "Alfa Engenharia",
        ficha: {},
      },
      "ct-org-2": {
        id: "ct-org-2",
        workspace_id: mockWs.id,
        channel: "whatsapp",
        wa_identity: "5511911110002@s.whatsapp.net",
        phone: "5511911110002",
        name: "Comercial Beta",
        name_source: "manual",
        source: "organic",
        person_id: null,
        person_name: null,
        organization_person_id: "org-2",
        organization_person_name: "Beta Logística",
        ficha: {},
      },
      "ct-plain-3": {
        id: "ct-plain-3",
        workspace_id: mockWs.id,
        channel: "whatsapp",
        wa_identity: "5511911110003@s.whatsapp.net",
        phone: "5511911110003",
        name: "Lead Avulso",
        name_source: "perfil",
        source: "organic",
        person_id: null,
        person_name: null,
        organization_person_id: null,
        organization_person_name: null,
        ficha: {},
      },
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return { data: threadsPayload };
      }
      if (url.includes("/messages")) {
        return { data: [] };
      }
      for (const id of Object.keys(contactsById)) {
        if (url.includes(`/conversa/contacts/${id}`)) {
          return { data: contactsById[id] };
        }
      }
      if (url.includes("/financas/person/")) {
        return { data: { kpis: { overdue_count: 0 } } };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    const leftSidebar = screen.getByLabelText("Sub-sidebar de conversas com contatos");
    const anaItem = (await within(leftSidebar).findByText("Ana WhatsApp")).closest("button");
    const betaItem = within(leftSidebar).getByText("Comercial Beta").closest("button");
    const plainItem = within(leftSidebar).getByText("Lead Avulso").closest("button");

    expect(anaItem).toBeTruthy();
    expect(betaItem).toBeTruthy();
    expect(plainItem).toBeTruthy();

    // 1. Sub-sidebar: Pessoa (primary), Organização (neutro), Sem vínculo (nenhum)
    const anaIcon = within(anaItem!).getByTestId("contact-person-link-icon");
    expect(anaIcon.getAttribute("data-link-kind")).toBe("person");
    expect(anaIcon.getAttribute("title")).toBe(
      "Pessoa: Ana Maria Souza · Org: Alfa Engenharia"
    );
    expect(anaItem!.innerHTML).toContain("ring-primary/40");

    const betaIcon = within(betaItem!).getByTestId("contact-person-link-icon");
    expect(betaIcon.getAttribute("data-link-kind")).toBe("organization");
    expect(betaIcon.getAttribute("title")).toBe("Org: Beta Logística");
    expect(betaItem!.innerHTML).toContain("ring-muted-foreground/35");

    expect(within(plainItem!).queryByTestId("contact-person-link-icon")).toBeNull();
    expect(plainItem!.innerHTML).not.toContain("ring-primary/40");
    expect(plainItem!.innerHTML).not.toContain("ring-muted-foreground/35");

    // 2. Cabeçalho da conversa ativa (Ana WhatsApp selecionada) + Ficha
    const headerBtn = screen.getByRole("button", {
      name: "Abrir Ficha de Ana WhatsApp",
    });
    const headerIcon = within(headerBtn).getByTestId("contact-person-link-icon");
    expect(headerIcon.getAttribute("data-link-kind")).toBe("person");
    expect(headerBtn.innerHTML).toContain("ring-primary/40");

    await user.click(headerBtn);
    const fichaAside = await screen.findByLabelText("Ficha de Qualificação do Contato");
    await waitFor(() => {
      const fichaIcon = within(fichaAside).getByTestId("contact-person-link-icon");
      expect(fichaIcon.getAttribute("data-link-kind")).toBe("person");
    });
  });

  it("exibe o mesmo indicador de Pessoa e Organização na listagem de /crm/contatos", async () => {
    mockRouterState.pathname = "/crm/contatos";
    mockRouterState.segments = ["crm", "contatos"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/contacts")) {
        return {
          data: [
            {
              id: "c-pes",
              workspace_id: mockWs.id,
              channel: "whatsapp",
              wa_identity: "5511988881111@s.whatsapp.net",
              phone: "5511988881111",
              name: "Contato Com Pessoa",
              name_source: "manual",
              source: "organic",
              person_id: "pes-1",
              person_name: "João Pessoa",
              organization_person_id: null,
              organization_person_name: null,
              ficha: {},
              updated_at: "2026-12-07T10:00:00Z",
            },
            {
              id: "c-org",
              workspace_id: mockWs.id,
              channel: "whatsapp",
              wa_identity: "5511988882222@s.whatsapp.net",
              phone: "5511988882222",
              name: "Contato Só Org",
              name_source: "manual",
              source: "organic",
              person_id: null,
              person_name: null,
              organization_person_id: "org-1",
              organization_person_name: "Empresa Zeta",
              ficha: {},
              updated_at: "2026-12-07T10:00:00Z",
            },
            {
              id: "c-none",
              workspace_id: mockWs.id,
              channel: "whatsapp",
              wa_identity: "5511988883333@s.whatsapp.net",
              phone: "5511988883333",
              name: "Contato Sem Vínculo",
              name_source: "perfil",
              source: "organic",
              person_id: null,
              person_name: null,
              organization_person_id: null,
              organization_person_name: null,
              ficha: {},
              updated_at: "2026-12-07T10:00:00Z",
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaContactsView />);

    const pesRow = (await screen.findByText("Contato Com Pessoa")).closest("tr");
    const orgRow = screen.getByText("Contato Só Org").closest("tr");
    const noneRow = screen.getByText("Contato Sem Vínculo").closest("tr");

    expect(pesRow).toBeTruthy();
    expect(orgRow).toBeTruthy();
    expect(noneRow).toBeTruthy();

    expect(
      within(pesRow!).getByTestId("contact-person-link-icon").getAttribute("data-link-kind")
    ).toBe("person");
    expect(pesRow!.innerHTML).toContain("ring-primary/40");

    expect(
      within(orgRow!).getByTestId("contact-person-link-icon").getAttribute("data-link-kind")
    ).toBe("organization");
    expect(orgRow!.innerHTML).toContain("ring-muted-foreground/35");

    expect(within(noneRow!).queryByTestId("contact-person-link-icon")).toBeNull();
  });
});
