import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { EMPTY_SUPRIMENTOS_KPIS } from "../../suprimentos_saldos/suprimentosApi";
import { SuprimentosInventarioView } from "../SuprimentosInventarioView";

const mockWs = {
  id: "ws-sup-inv-1",
  name: "Workspace Suprimentos",
  slug: "ws-sup-inv",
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

describe("SuprimentosInventarioView — 3. Justificar Faltas (Itens Serializados)", () => {
  it("pré-gera N linhas para item serializado com QTD fixa em 1, oculta 'Preencher', abate +1 apenas ao informar Serial e bloqueia seriais duplicados", async () => {
    const user = userEvent.setup();

    const mockBootstrap = {
      kpis: EMPTY_SUPRIMENTOS_KPIS,
      units: [],
      departments: [],
      operation_types: [],
      depots: [],
      materials: [],
      services: [],
      balances: [],
      operations: [],
      serials: [],
      rfo_checks: [],
      persons: [],
      inventories: [
        {
          id: "inv-001",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0001",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO CENTRAL",
          requester_person_id: "req-1",
          requester_person_name: "ALLOHA FIBRA",
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-11",
          closed_at: "2026-11-11T10:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 2,
          material_counted: 2,
          divergent_items: 2,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-11T09:00:00Z",
          updated_at: "2026-11-11T10:00:00Z",
          items_snapshot: [
            {
              material_id: "mat-serial-1",
              code: "MAT-001",
              requester_code: "ATFX777",
              name: "ROTEADOR BORDA MIKROTIK HEX S",
              has_serial_number: true,
              expected_qty: 0,
              requester_qty: -3,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 3,
              justifications: [],
              justified_qty: 0,
              remaining_to_justify_qty: -3,
            },
            {
              material_id: "mat-qty-1",
              code: "MAT-002",
              requester_code: "ATFX888",
              name: "CABO OPTICO ASU 80 12FO",
              has_serial_number: false,
              expected_qty: 0,
              requester_qty: -10,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 10,
              justifications: [],
              justified_qty: 0,
              remaining_to_justify_qty: -10,
            },
          ],
        },
      ],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });
    const putSpy = vi
      .spyOn(AXIOS_INSTANCE, "put")
      .mockResolvedValue({ data: mockBootstrap.inventories[0] });

    render(<SuprimentosInventarioView />);

    await waitFor(() => {
      expect(screen.getByText("INV-0001")).toBeInTheDocument();
    });

    // Abre o menu Kebab do inventário INV-0001 e clica em "3. Justificar Faltas"
    const invRow = screen.getByText("INV-0001").closest("tr")!;
    const kebabBtn = within(invRow).getByRole("button");
    await user.click(kebabBtn);

    const justificarMenu = await screen.findByText("3. Justificar Faltas");
    await user.click(justificarMenu);

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0001")).toBeInTheDocument();
    });

    // Item serializado com falta -3 deve pré-gerar exatamente 3 campos de Serial e 3 textos fixos "1"
    const serialInputs = screen.getAllByPlaceholderText("Serial...");
    expect(serialInputs).toHaveLength(3);

    const fixedOnes = screen.getAllByTitle("Item serializado: quantidade imutável em 1");
    expect(fixedOnes).toHaveLength(3);
    fixedOnes.forEach((el) => {
      expect(el).toHaveTextContent("1");
      expect(el.tagName).toBe("SPAN");
    });

    // Enquanto nenhum Serial for digitado, a falta restante do material serializado continua -3
    expect(
      screen.getByText(/Falta inicial: -3 — informe o serial nas linhas abaixo/i)
    ).toBeInTheDocument();

    // Verifica que no menu Kebab da 1ª linha filha serializada NÃO existe "Preencher"
    const firstChildRow = serialInputs[0].closest("tr")!;
    const childKebab = within(firstChildRow).getByRole("button");
    await user.click(childKebab);
    expect(screen.queryByText("Preencher")).not.toBeInTheDocument();
    expect(screen.getByText("Adicionar Linha")).toBeInTheDocument();
    expect(screen.getByText("Duplicar Linha")).toBeInTheDocument();
    expect(screen.getByText("Excluir Linha")).toBeInTheDocument();
    // Fecha o menu clicando novamente
    await user.click(childKebab);

    // Preenche 1º serial -> deve abater +1 imediatamente (Justificado: +1)
    await user.type(serialInputs[0], "SN-MK-101");
    expect(
      screen.getByText(/Falta inicial: -3 • Justificado: \+1 \(1 lançamento\(s\)\)/i)
    ).toBeInTheDocument();

    // Digita o MESMO serial na 2ª linha -> deve acusar duplicidade e desabilitar o botão Salvar
    await user.type(serialInputs[1], "sn-mk-101");
    expect(
      screen.getByText(/Serial duplicado detectado/i)
    ).toBeInTheDocument();
    const saveBtn = screen.getByRole("button", { name: /^Salvar$/i });
    expect(saveBtn).toBeDisabled();

    // Corrige o 2º serial para único -> habilita Salvar e contabiliza +2
    await user.clear(serialInputs[1]);
    await user.type(serialInputs[1], "SN-MK-102");
    expect(
      screen.getByText(/Falta inicial: -3 • Justificado: \+2 \(2 lançamento\(s\)\)/i)
    ).toBeInTheDocument();
    expect(saveBtn).not.toBeDisabled();

    // Salva e valida que apenas as 2 linhas com Serial foram enviadas com quantity = 1
    await user.click(saveBtn);
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledTimes(1);
    });
    const sentPayload = putSpy.mock.calls[0][1] as {
      items: Array<{
        material_id: string;
        justifications: Array<{ serial_number: string; quantity: number }>;
      }>;
    };
    const sentSerialItem = sentPayload.items.find(
      (i) => i.material_id === "mat-serial-1"
    )!;
    expect(sentSerialItem.justifications).toHaveLength(2);
    expect(sentSerialItem.justifications[0]).toMatchObject({
      serial_number: "SN-MK-101",
      quantity: 1,
    });
    expect(sentSerialItem.justifications[1]).toMatchObject({
      serial_number: "SN-MK-102",
      quantity: 1,
    });

    getSpy.mockRestore();
    putSpy.mockRestore();
  });
});
