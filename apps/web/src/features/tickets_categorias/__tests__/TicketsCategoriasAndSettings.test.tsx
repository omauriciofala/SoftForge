import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { resolveSliceSettings } from "@/features/settings-registry";
import { ticketsApi, TicketsBootstrapResponse } from "@/features/tickets_chamados/ticketsApi";
import { TicketsSegmentosView } from "@/features/tickets_segmentos/TicketsSegmentosView";
import { TicketsCategoriasView } from "../TicketsCategoriasView";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/tkt/chamados",
    segments: ["tkt", "chamados"],
    navigate: mockNavigate,
  }),
}));

const mockWs = {
  id: "ws-tkt-cat-1",
  name: "Workspace Tickets",
  slug: "ws-tkt-cat",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-01T00:00:00Z",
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

function makeBootstrap(overrides?: Partial<TicketsBootstrapResponse>): TicketsBootstrapResponse {
  return {
    kpis: {
      tickets_total: 0,
      tickets_open: 0,
      tickets_in_progress: 0,
      tickets_closed: 0,
      tickets_critical: 0,
      tasks_total: 0,
      tasks_open: 0,
      tasks_in_progress: 0,
      tasks_completed: 0,
      occurs_total: 0,
      occurs_mobilized: 0,
      occurs_displaced: 0,
      occurs_resolving: 0,
      occurs_closed: 0,
    },
    categories: [
      {
        id: "cat-b2b",
        workspace_id: mockWs.id,
        code: "B2B",
        name: "B2B Corporativo / Dedicado",
        description: "Clientes corporativos",
        is_active: true,
        created_at: "2026-12-07T00:00:00Z",
        updated_at: "2026-12-07T00:00:00Z",
      },
      {
        id: "cat-iot",
        workspace_id: mockWs.id,
        code: "IOT",
        name: "Rede IoT / Telemetria",
        description: "Sensores em campo",
        is_active: true,
        created_at: "2026-12-07T00:00:00Z",
        updated_at: "2026-12-07T00:00:00Z",
      },
    ],
    segments: [
      {
        id: "seg-1",
        workspace_id: mockWs.id,
        code: "SEG-B2B",
        name: "Corporativo B2B",
        category_type: "B2B",
        sla_hours: 4,
        is_active: true,
        description: "SLA 4h",
        created_at: "2026-12-07T00:00:00Z",
        updated_at: "2026-12-07T00:00:00Z",
      },
    ],
    channels: [],
    status_configs: [],
    task_templates: [],
    tickets: [],
    tasks: [],
    field_occurs: [],
    persons: [],
    depots: [],
    materials: [],
    ...overrides,
  };
}

describe("Categorias / Tipos de Rede separadas de Segmentos (/tkt/cat & Drawer)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockClear();
  });

  it("separa Segmentos (/tkt/seg) e Categorias / Tipos de Rede (/tkt/cat) no Drawer de tickets_chamados", async () => {
    const resolved = resolveSliceSettings("tickets_chamados");
    expect(resolved.auxiliaryRoutes.map((r) => ({ id: r.id, title: r.title, href: r.href }))).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ id: "tickets_segmentos", title: "Segmentos", href: "/tkt/seg" }),
        expect.objectContaining({
          id: "tickets_categorias",
          title: "Categorias / Tipos de Rede",
          href: "/tkt/cat",
        }),
      ])
    );

    const user = userEvent.setup();
    const onClose = vi.fn();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: {
        is_enabled: true,
        audit_mutations: true,
        emit_webhooks: true,
        custom_params: {},
        role_permissions: [],
      },
    });

    render(
      <SliceSettingsDrawer
        open={true}
        onClose={onClose}
        sliceId="tickets_chamados"
        sliceLabel="Chamados"
        sliceSlug="chamados"
      />
    );

    expect(await screen.findByText("Segmentos")).toBeInTheDocument();
    const catCard = await screen.findByText("Categorias / Tipos de Rede");
    expect(catCard).toBeInTheDocument();

    await user.click(catCard);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(mockNavigate).toHaveBeenCalledWith("/tkt/cat");
  });

  it("lista, cria, edita categorias em TicketsCategoriasView e exibe erro ao bloquear exclusão em uso", async () => {
    const user = userEvent.setup();
    const categoriesState = makeBootstrap().categories;

    vi.spyOn(ticketsApi, "getBootstrap").mockImplementation(async () =>
      makeBootstrap({ categories: [...categoriesState] })
    );
    const createSpy = vi.spyOn(ticketsApi, "createCategory").mockImplementation(async (_ws, body) => {
      const created = {
        id: "cat-new",
        workspace_id: mockWs.id,
        code: body.code,
        name: body.name,
        description: body.description,
        is_active: body.is_active,
        created_at: "2026-12-07T01:00:00Z",
        updated_at: "2026-12-07T01:00:00Z",
      };
      categoriesState.push(created);
      return created;
    });
    const updateSpy = vi
      .spyOn(ticketsApi, "updateCategory")
      .mockImplementation(async (_ws, catId, body) => {
        const target = categoriesState.find((c) => c.id === catId)!;
        Object.assign(target, body);
        return target;
      });
    const deleteSpy = vi.spyOn(ticketsApi, "deleteCategory").mockRejectedValue({
      response: {
        status: 409,
        data: {
          detail:
            "Não é possível excluir a categoria 'B2B' porque 1 segmento(s) ainda estão vinculados a ela.",
        },
      },
    });

    render(<TicketsCategoriasView />);

    expect(await screen.findByText("B2B Corporativo / Dedicado")).toBeInTheDocument();
    expect(screen.getByText("Rede IoT / Telemetria")).toBeInTheDocument();

    // Criar nova categoria
    await user.click(screen.getByRole("button", { name: /Nova Categoria/i }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByPlaceholderText("Ex: BACKBONE, FTTH, IOT"), "m2m");
    await user.type(
      within(dialog).getByPlaceholderText("Ex: Backbone / Transporte DWDM"),
      "Rede M2M Dedicada"
    );
    await user.click(within(dialog).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(mockWs.id, {
        code: "M2M",
        name: "Rede M2M Dedicada",
        description: null,
        is_active: true,
      });
    });

    // Editar primeira categoria
    const firstRow = screen.getByText("B2B Corporativo / Dedicado").closest("tr")!;
    await user.click(within(firstRow).getByRole("button", { name: "Ações do registro" }));
    await user.click(screen.getByText("Editar Categoria"));
    const editDialog = screen.getByRole("dialog");
    const nameInput = within(editDialog).getByDisplayValue("B2B Corporativo / Dedicado");
    await user.clear(nameInput);
    await user.type(nameInput, "B2B Enterprise");
    await user.click(within(editDialog).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        mockWs.id,
        "cat-b2b",
        expect.objectContaining({ code: "B2B", name: "B2B Enterprise" })
      );
    });

    // Tentar excluir categoria vinculada -> exibe alerta HTTP 409
    const updatedFirstRow = (await screen.findByText("B2B Enterprise")).closest("tr")!;
    await user.click(within(updatedFirstRow).getByRole("button", { name: "Ações do registro" }));
    await user.click(screen.getByText("Excluir Categoria"));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(mockWs.id, "cat-b2b");
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Não é possível excluir a categoria 'B2B' porque 1 segmento(s) ainda estão vinculados a ela."
    );
  });

  it("carrega dinamicamente as categorias no SearchableSelect de TicketsSegmentosView", async () => {
    const user = userEvent.setup();
    vi.spyOn(ticketsApi, "getBootstrap").mockResolvedValue(makeBootstrap());

    render(<TicketsSegmentosView />);

    expect(await screen.findByText("Segmentos Operacionais")).toBeInTheDocument();
    expect(await screen.findByText("B2B Corporativo / Dedicado")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Novo Segmento/i }));
    const dialog = screen.getByRole("dialog");

    // Abre o SearchableSelect de Categoria / Tipo de Rede
    const triggerBtn = within(dialog).getByRole("combobox");
    await user.click(triggerBtn);

    expect(await screen.findByText("IOT — Rede IoT / Telemetria")).toBeInTheDocument();
  });
});
