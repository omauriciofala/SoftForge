import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { SuprimentosMateriaisView } from "../SuprimentosMateriaisView";

const mockWs = {
  id: "ws-suprimentos-1",
  name: "Workspace Suprimentos",
  slug: "ws-suprimentos",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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

describe("SuprimentosMateriaisView — Código Principal por Solicitante", () => {
  it("exibe apenas o código principal e o nome do solicitante na grade (sem códigos equivalentes) e permite promover outro código a principal com o botão de estrela", async () => {
    const user = userEvent.setup();

    const mockBootstrap = {
      summary: {
        materials_count: 1,
        serial_materials_count: 0,
        services_count: 0,
        depots_count: 1,
        units_count: 1,
        departments_count: 1,
        operation_types_count: 0,
        operations_count: 0,
        available_serials_count: 0,
        applied_serials_count: 0,
        open_inventories_count: 0,
        total_stock_value: 0,
      },
      units: [
        {
          id: "unit-1",
          workspace_id: "ws-suprimentos-1",
          code: 1,
          symbol: "M",
          name: "Metro",
          allows_fraction: true,
          is_active: true,
          materials_count: 1,
          services_count: 0,
          created_at: "2026-11-01T00:00:00Z",
          updated_at: "2026-11-01T00:00:00Z",
        },
      ],
      departments: [],
      operation_types: [],
      depots: [
        {
          id: "dep-1",
          workspace_id: "ws-suprimentos-1",
          code: "DEP-01",
          name: "ALLOHA FIBRA",
          position_level: 1,
          parent_id: null,
          parent_name: null,
          department_id: null,
          department_name: null,
          responsible_person_id: null,
          responsible_person_name: null,
          requester_person_id: "person-alloha",
          requester_person_name: "ALLOHA FIBRA",
          owner_type: "warehouse",
          zip_code: null,
          street: null,
          number: null,
          complement: null,
          neighborhood: null,
          city: null,
          state: null,
          segments: [],
          is_active: true,
          notes: null,
          children_count: 0,
          total_balance_qty: 0,
          serials_count: 0,
          created_at: "2026-11-01T00:00:00Z",
          updated_at: "2026-11-01T00:00:00Z",
        },
      ],
      materials: [
        {
          id: "mat-1",
          workspace_id: "ws-suprimentos-1",
          code: "MAT-0001",
          code_own: null,
          name: "CABO OPTICO DROP COMPACTO 1FO",
          short_name: "DROP 1FO",
          legacy_name: null,
          unit_id: "unit-1",
          unit_symbol: "M",
          unit_name: "Metro",
          department_id: null,
          department_name: null,
          has_serial_number: false,
          has_batch_number: false,
          app_control_enabled: true,
          is_blocked: false,
          min_stock: 0,
          unit_cost: 1.5,
          requester_codes: [
            {
              requester_person_id: "person-alloha",
              requester_name: "ALLOHA FIBRA",
              code: "ATFX200100",
            },
            {
              requester_person_id: "person-alloha",
              requester_name: "ALLOHA FIBRA",
              code: "ATFX200999",
            },
          ],
          notes: null,
          total_entries: 0,
          total_exits: 0,
          total_balance: 100,
          applied_ram_qty: 0,
          serials_count: 0,
          created_at: "2026-11-01T00:00:00Z",
          updated_at: "2026-11-01T00:00:00Z",
        },
      ],
      services: [],
      balances: [],
      operations: [],
      serials: [],
      inventories: [],
      persons: [
        {
          id: "person-alloha",
          code: 10,
          name: "ALLOHA FIBRA",
          document: null,
          roles: ["cliente"],
          is_requester: true,
        },
      ],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: mockBootstrap } as any);
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as any);

    render(<SuprimentosMateriaisView />);

    await waitFor(() => {
      expect(screen.getByText("ATFX200100")).toBeInTheDocument();
    });
    expect(screen.getByText("ALLOHA FIBRA")).toBeInTheDocument();
    expect(screen.queryByText(/Equiv\.:/i)).not.toBeInTheDocument();
    expect(screen.queryByText("ATFX200999")).not.toBeInTheDocument();

    // Abre o menu Kebab da linha e clica em Editar Material
    const actionTrigger = screen.getByRole("button", { name: /Ações do registro/i });
    await user.click(actionTrigger);

    const editItem = await screen.findByText("Editar Material", {}, { timeout: 10000 });
    await user.click(editItem);

    // Verifica que o modal abriu em Tela Cheia (size="full")
    expect(
      screen.getByRole("button", { name: /Restaurar janela/i })
    ).toBeInTheDocument();

    // Verifica que Descrição Completa do Material * é o 1º campo de texto do formulário no modal
    const modalForm = document.getElementById("material-catalog-form");
    expect(modalForm).not.toBeNull();
    const formLabels = Array.from(modalForm!.querySelectorAll("label")).map((el) =>
      el.textContent?.trim()
    );
    expect(formLabels[0]).toBe("Descrição Completa do Material *");
    expect(formLabels[1]).toBe("Código SKU");

    // Verifica que ATFX200100 está como principal (1º) e ATFX200999 como secundário (2º)
    expect(
      screen.getByRole("button", {
        name: /Código principal do solicitante: ATFX200100/i,
      })
    ).toBeInTheDocument();

    const promoteBtn = screen.getByRole("button", {
      name: /Definir ATFX200999 como principal do solicitante/i,
    });
    await user.click(promoteBtn);

    // Após clicar na estrela, ATFX200999 passa a ser o código principal do solicitante
    expect(
      screen.getByRole("button", {
        name: /Código principal do solicitante: ATFX200999/i,
      })
    ).toBeInTheDocument();

    const saveBtn = screen.getByRole("button", { name: /^Salvar$/i });
    expect(saveBtn).toHaveAttribute("title", "Salvar (Ctrl + S)");
    expect(saveBtn).toHaveAttribute("data-sf-save-button", "true");
    await user.keyboard("{Control>}s{/Control}");

    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-suprimentos-1/suprimentos/materials/mat-1",
        expect.objectContaining({
          requester_codes: [
            {
              requester_person_id: "person-alloha",
              requester_name: "ALLOHA FIBRA",
              code: "ATFX200999",
            },
            {
              requester_person_id: "person-alloha",
              requester_name: "ALLOHA FIBRA",
              code: "ATFX200100",
            },
          ],
        })
      );
    });
  });
});
