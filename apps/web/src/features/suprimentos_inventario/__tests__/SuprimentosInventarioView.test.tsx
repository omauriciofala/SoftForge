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

describe("SuprimentosInventarioView — 3. Justificar Faltas (Linha em Branco Automática & Autosave)", () => {
  it("pré-gera N linhas para item serializado com QTD fixa em 1, oculta 'Preencher', bloqueia seriais duplicados e salva automaticamente sem botão Salvar", async () => {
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

    await user.click(await screen.findByRole("button", { name: "Todos" }));
    await waitFor(() => {
      expect(screen.getByText("INV-0001")).toBeInTheDocument();
    });

    const invRow = screen.getByText("INV-0001").closest("tr")!;
    const kebabBtn = within(invRow).getByRole("button");
    await user.click(kebabBtn);

    const justificarMenu = await screen.findByText("3. Justificar Faltas");
    await user.click(justificarMenu);

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0001")).toBeInTheDocument();
    });

    // Não deve existir botão manual "Salvar" no modal 3. Justificar Faltas
    expect(screen.queryByRole("button", { name: /^Salvar$/i })).not.toBeInTheDocument();
    expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
      /Salvamento automático/i
    );

    // Item serializado com falta -3 deve pré-gerar exatamente 3 campos de Serial e 3 textos fixos "1"
    const serialInputs = screen.getAllByPlaceholderText("Serial...");
    expect(serialInputs).toHaveLength(3);

    const fixedOnes = screen.getAllByTitle("Item serializado: quantidade imutável em 1");
    expect(fixedOnes).toHaveLength(3);
    fixedOnes.forEach((el) => {
      expect(el).toHaveTextContent("1");
      expect(el.tagName).toBe("SPAN");
    });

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
    await user.click(childKebab);

    // Preenche 1º serial -> deve abater +1 e disparar salvamento automático
    await user.type(serialInputs[0], "SN-MK-101");
    expect(
      screen.getByText(/Falta inicial: -3 • Justificado: \+1 \(1 lançamento\(s\)\)/i)
    ).toBeInTheDocument();

    await waitFor(
      () => {
        expect(putSpy).toHaveBeenCalledTimes(1);
      },
      { timeout: 2000 }
    );

    // Digita o MESMO serial na 2ª linha -> sinaliza duplicidade e bloqueia exportação
    await user.type(serialInputs[1], "sn-mk-101");
    expect(screen.getByText(/Serial duplicado detectado/i)).toBeInTheDocument();
    expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
      /Aguardando correção/i
    );
    const exportBtn = screen.getByRole("button", { name: /Exportar Planilha/i });
    expect(exportBtn).toBeDisabled();

    // Corrige o 2º serial para único -> grava sozinho com os 2 seriais válidos
    await user.clear(serialInputs[1]);
    await user.type(serialInputs[1], "SN-MK-102");
    expect(
      screen.getByText(/Falta inicial: -3 • Justificado: \+2 \(2 lançamento\(s\)\)/i)
    ).toBeInTheDocument();

    await waitFor(
      () => {
        expect(putSpy.mock.calls.length).toBeGreaterThanOrEqual(2);
        expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
          /Salvo automaticamente/i
        );
      },
      { timeout: 2000 }
    );

    const lastPayload = putSpy.mock.calls[putSpy.mock.calls.length - 1][1] as {
      items: Array<{
        material_id: string;
        justifications: Array<{ serial_number: string; quantity: number }>;
      }>;
    };
    const sentSerialItem = lastPayload.items.find(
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

  it("ao buscar pelo código (principal ou equivalente) traz a linha já preenchida + 1 linha em branco enquanto houver saldo < 0, cria a próxima ao digitar e recolhe sobra vazia ao zerar em 0", async () => {
    const user = userEvent.setup();

    const mockBootstrap = {
      kpis: EMPTY_SUPRIMENTOS_KPIS,
      units: [],
      departments: [],
      operation_types: [],
      depots: [],
      materials: [
        {
          id: "mat-partial-1",
          workspace_id: "ws-sup-inv-1",
          code: "6C7B",
          code_own: "INT-401",
          name: "ABRACADEIRA BAP 4 DTC113",
          short_name: null,
          legacy_name: null,
          unit_id: null,
          unit_symbol: "UN",
          unit_name: "Unidade",
          department_id: null,
          department_name: null,
          has_serial_number: false,
          has_batch_number: false,
          app_control_enabled: false,
          is_blocked: false,
          min_stock: 0,
          unit_cost: 0,
          requester_codes: [
            { requester_name: "ALLOHA FIBRA", code: "ATFX200401" },
            { requester_name: "ALLOHA FIBRA", code: "EQ-9901" },
          ],
          notes: null,
          total_entries: 0,
          total_exits: 0,
          total_balance: 0,
          applied_ram_qty: 0,
          serials_count: 0,
          created_at: "2026-11-11T00:00:00Z",
          updated_at: "2026-11-11T00:00:00Z",
        },
      ],
      services: [],
      balances: [],
      operations: [],
      serials: [],
      rfo_checks: [],
      persons: [],
      inventories: [
        {
          id: "inv-002",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0002",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO CENTRAL",
          requester_person_id: "req-1",
          requester_person_name: "ALLOHA FIBRA",
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-12",
          closed_at: "2026-11-12T10:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 2,
          material_counted: 2,
          divergent_items: 2,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-12T09:00:00Z",
          updated_at: "2026-11-12T10:00:00Z",
          items_snapshot: [
            {
              material_id: "mat-partial-1",
              code: "6C7B",
              requester_code: "ATFX200401",
              name: "ABRACADEIRA BAP 4 DTC113",
              has_serial_number: false,
              expected_qty: 0,
              requester_qty: -37,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 37,
              justifications: [
                {
                  id: "just-saved-1",
                  serial_number: "",
                  quantity: 25,
                  protocol: "26032026-75905",
                  work_order_ref: "",
                  occurrence_type: "APLICADO EM CAMPO",
                  notes: "",
                },
              ],
              justified_qty: 25,
              remaining_to_justify_qty: -12,
            },
            {
              material_id: "mat-other-2",
              code: "FB32",
              requester_code: "ATFX200573",
              name: "CONECTOR MECANICO SC-UPC",
              has_serial_number: false,
              expected_qty: 0,
              requester_qty: -68,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 68,
              justifications: [],
              justified_qty: 0,
              remaining_to_justify_qty: -68,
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

    await user.click(await screen.findByRole("button", { name: "Todos" }));
    await waitFor(() => {
      expect(screen.getByText("INV-0002")).toBeInTheDocument();
    });

    const invRow = screen.getByText("INV-0002").closest("tr")!;
    await user.click(within(invRow).getByRole("button"));
    await user.click(await screen.findByText("3. Justificar Faltas"));

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0002")).toBeInTheDocument();
    });

    // Pesquisa pelo código equivalente EQ-9901 (ou ATFX200401)
    const searchInput = screen.getByPlaceholderText(
      /Buscar por código, material, serial, protocolo ou OS/i
    );
    await user.type(searchInput, "EQ-9901");

    // Deve ocultar o outro material (ATFX200573) e exibir ATFX200401 com #1 (25) + #2 em branco!
    expect(screen.queryByText("CONECTOR MECANICO SC-UPC")).not.toBeInTheDocument();
    expect(screen.getByText("ABRACADEIRA BAP 4 DTC113")).toBeInTheDocument();
    expect(screen.getByText("↳ #1")).toBeInTheDocument();
    expect(screen.getByText("↳ #2")).toBeInTheDocument();

    const qtyInputs = screen.getAllByPlaceholderText("0") as HTMLInputElement[];
    expect(qtyInputs).toHaveLength(2);
    expect(qtyInputs[0].value).toBe("25");
    expect(qtyInputs[1].value).toBe("");

    // Digita 5 na linha em branco ↳ #2 (restante vai para -7 < 0) -> cria ↳ #3 em branco e salva sozinho
    await user.type(qtyInputs[1], "5");
    expect(screen.getByText("↳ #3")).toBeInTheDocument();

    await waitFor(
      () => {
        expect(putSpy).toHaveBeenCalledTimes(1);
        expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
          /Salvo automaticamente/i
        );
      },
      { timeout: 2000 }
    );

    // Completa ↳ #2 para 12 (zerando a falta -37 + 25 + 12 = 0) -> recolhe ↳ #3 vazia e salva sozinho
    const updatedQtyInputs = screen.getAllByPlaceholderText("0") as HTMLInputElement[];
    await user.clear(updatedQtyInputs[1]);
    await user.type(updatedQtyInputs[1], "12");

    expect(screen.queryByText("↳ #3")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Falta zerada")).toBeInTheDocument();

    await waitFor(
      () => {
        const lastCall = putSpy.mock.calls[putSpy.mock.calls.length - 1][1] as {
          items: Array<{
            material_id: string;
            justifications: Array<{ quantity: number }>;
          }>;
        };
        const savedMat = lastCall.items.find((i) => i.material_id === "mat-partial-1");
        expect(savedMat?.justifications.map((j) => j.quantity)).toEqual([25, 12]);
      },
      { timeout: 2000 }
    );

    getSpy.mockRestore();
    putSpy.mockRestore();
  });

  it("protege rascunho local em queda de rede, reenvia ao reconectar (online) e reabre automaticamente após relogin", async () => {
    localStorage.clear();
    const user = userEvent.setup();

    const mockBootstrap = {
      kpis: EMPTY_SUPRIMENTOS_KPIS,
      units: [],
      departments: [],
      operation_types: [],
      depots: [
        {
          id: "dep-p3-1",
          workspace_id: "ws-sup-inv-1",
          code: "P00306",
          name: "ALMOXARIFADO CENTRAL",
          position_level: 3,
          parent_id: null,
          parent_name: null,
          department_id: null,
          department_name: null,
          responsible_person_id: null,
          responsible_person_name: null,
          requester_person_id: "req-1",
          requester_person_name: "ALLOHA FIBRA",
          owner_type: "PROPRIO",
          zip_code: null,
          street: null,
          number: null,
          complement: null,
          neighborhood: null,
          city: "BELO HORIZONTE",
          state: "MG",
          segments: [],
          is_active: true,
          notes: null,
          children_count: 0,
          total_balance_qty: 0,
          serials_count: 0,
          created_at: "2026-11-11T00:00:00Z",
          updated_at: "2026-11-11T00:00:00Z",
        },
      ],
      materials: [],
      services: [],
      balances: [],
      operations: [],
      serials: [],
      rfo_checks: [],
      persons: [],
      inventories: [
        {
          id: "inv-003",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0003",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO CENTRAL",
          requester_person_id: "req-1",
          requester_person_name: "ALLOHA FIBRA",
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-12",
          closed_at: "2026-11-12T10:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 1,
          material_counted: 1,
          divergent_items: 1,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-12T09:00:00Z",
          updated_at: "2026-11-12T10:00:00Z",
          items_snapshot: [
            {
              material_id: "mat-draft-1",
              code: "AB99",
              requester_code: "ATFX999",
              name: "CABO DROP 1FO",
              has_serial_number: false,
              expected_qty: 0,
              requester_qty: -20,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 20,
              justifications: [],
              justified_qty: 0,
              remaining_to_justify_qty: -20,
            },
          ],
        },
      ],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });

    let shouldFailOffline = true;
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockImplementation(async () => {
      if (shouldFailOffline) {
        throw new Error("Network Error");
      }
      return { data: mockBootstrap.inventories[0] };
    });

    const { unmount } = render(<SuprimentosInventarioView />);

    await user.click(await screen.findByRole("button", { name: "Todos" }));
    await waitFor(() => {
      expect(screen.getByText("INV-0003")).toBeInTheDocument();
    });

    const invRow = screen.getByText("INV-0003").closest("tr")!;
    await user.click(within(invRow).getByRole("button"));
    await user.click(await screen.findByText("3. Justificar Faltas"));

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0003")).toBeInTheDocument();
    });

    const draftKey = "softforge_inv_just_draft:ws-sup-inv-1:inv-003";
    const qtyInputs = screen.getAllByPlaceholderText("0") as HTMLInputElement[];
    await user.type(qtyInputs[0], "8");

    // Rascunho local gravado imediatamente no localStorage e aviso de sem conexão exibido após tentativa
    expect(localStorage.getItem(draftKey)).toBeTruthy();

    await waitFor(
      () => {
        expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
          /Sem conexão — rascunho salvo localmente/i
        );
      },
      { timeout: 2000 }
    );

    // Conexão retorna -> dispara evento 'online', salva automaticamente e limpa o rascunho local!
    shouldFailOffline = false;
    window.dispatchEvent(new Event("online"));

    await waitFor(
      () => {
        expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
          /Salvo automaticamente/i
        );
        expect(localStorage.getItem(draftKey)).toBeNull();
      },
      { timeout: 2000 }
    );

    unmount();

    // Cenário pós-relogin de 7 dias: rascunho + marcador de reabertura abrem o modal e sincronizam sozinho
    putSpy.mockClear();
    localStorage.setItem("softforge_inv_reopen_just:ws-sup-inv-1", "inv-003");
    localStorage.setItem(
      draftKey,
      JSON.stringify({
        updatedAt: Date.now(),
        materials: {
          "mat-draft-1": [
            {
              serial_number: "",
              quantity: 15,
              protocol: "PROTO-RELOGIN",
              work_order_ref: "OS-77",
              occurrence_type: "APLICADO EM CAMPO",
              notes: "Recuperado",
            },
          ],
        },
      })
    );

    render(<SuprimentosInventarioView />);

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0003")).toBeInTheDocument();
    });

    await waitFor(
      () => {
        expect(putSpy).toHaveBeenCalledTimes(1);
        expect(screen.getByTestId("just-autosave-status")).toHaveTextContent(
          /Salvo automaticamente/i
        );
        expect(localStorage.getItem(draftKey)).toBeNull();
      },
      { timeout: 2000 }
    );

    getSpy.mockRestore();
    putSpy.mockRestore();
  });

  it("exibe coluna 'Tipo de Justificativa' (sem 'Tipo da Ocorrência'), pré-seleciona o tipo padrão do cadastro e preserva valores históricos inativados", async () => {
    localStorage.clear();
    const user = userEvent.setup();

    const mockBootstrap = {
      kpis: EMPTY_SUPRIMENTOS_KPIS,
      units: [],
      departments: [],
      operation_types: [],
      justification_types: [
        {
          id: "jt-1",
          workspace_id: "ws-sup-inv-1",
          code: 1,
          name: "APLICADO EM CAMPO",
          description: "Aplicação em campo",
          is_default: false,
          is_active: true,
          usages_count: 2,
          created_at: "2026-11-13T10:00:00Z",
          updated_at: "2026-11-13T10:00:00Z",
        },
        {
          id: "jt-2",
          workspace_id: "ws-sup-inv-1",
          code: 2,
          name: "SINISTRO CLIMÁTICO",
          description: "Padrão customizado pelo workspace",
          is_default: true,
          is_active: true,
          usages_count: 0,
          created_at: "2026-11-13T10:00:00Z",
          updated_at: "2026-11-13T10:00:00Z",
        },
        {
          id: "jt-3",
          workspace_id: "ws-sup-inv-1",
          code: 3,
          name: "MOTIVO LEGADO INATIVO",
          description: "Inativado posteriormente",
          is_default: false,
          is_active: false,
          usages_count: 1,
          created_at: "2026-11-13T10:00:00Z",
          updated_at: "2026-11-13T10:00:00Z",
        },
      ],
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
          id: "inv-004",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0004",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO CENTRAL",
          requester_person_id: "req-1",
          requester_person_name: "ALLOHA FIBRA",
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-13",
          closed_at: "2026-11-13T10:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 1,
          material_counted: 1,
          divergent_items: 1,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-13T09:00:00Z",
          updated_at: "2026-11-13T10:00:00Z",
          items_snapshot: [
            {
              material_id: "mat-jt-1",
              code: "MAT-JT",
              requester_code: "ATFX9001",
              name: "CONECTOR OPTICO APC",
              has_serial_number: false,
              expected_qty: 0,
              requester_qty: -10,
              counted_qty: 0,
              difference_qty: 0,
              requester_difference_qty: 10,
              justifications: [
                {
                  id: "just-hist-1",
                  serial_number: "",
                  quantity: 4,
                  protocol: "PROTO-HIST",
                  work_order_ref: "",
                  occurrence_type: "MOTIVO LEGADO INATIVO",
                  notes: "",
                },
              ],
              justified_qty: 4,
              remaining_to_justify_qty: -6,
            },
          ],
        },
      ],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });

    render(<SuprimentosInventarioView />);

    await user.click(await screen.findByRole("button", { name: "Todos" }));
    await waitFor(() => {
      expect(screen.getByText("INV-0004")).toBeInTheDocument();
    });

    const invRow = screen.getByText("INV-0004").closest("tr")!;
    await user.click(within(invRow).getByRole("button"));
    await user.click(await screen.findByText("3. Justificar Faltas"));

    await waitFor(() => {
      expect(screen.getByText("3. Justificar Faltas — INV-0004")).toBeInTheDocument();
    });

    expect(screen.getByText("Tipo de Justificativa")).toBeInTheDocument();
    expect(screen.queryByText("Tipo da Ocorrência")).not.toBeInTheDocument();

    const selects = screen.getAllByLabelText("Tipo de Justificativa") as HTMLSelectElement[];
    expect(selects).toHaveLength(2);
    // Linha #1 já salva mantém o valor histórico mesmo estando inativo
    expect(selects[0].value).toBe("MOTIVO LEGADO INATIVO");
    // Linha #2 em branco já vem pré-selecionada com o padrão inicial do cadastro ('SINISTRO CLIMÁTICO')
    expect(selects[1].value).toBe("SINISTRO CLIMÁTICO");
    // E na linha #2 nova, o motivo inativo NÃO aparece como opção para novos lançamentos
    const newLineOptions = Array.from(selects[1].options).map((o) => o.value);
    expect(newLineOptions).toContain("APLICADO EM CAMPO");
    expect(newLineOptions).toContain("SINISTRO CLIMÁTICO");
    expect(newLineOptions).not.toContain("MOTIVO LEGADO INATIVO");

    getSpy.mockRestore();
  });
});

describe("SuprimentosInventarioView — Filtro padrão Em Andamento e pílulas (/sup/inv)", () => {
  it("inicia com a pílula 'Em Andamento' selecionada na ordem Em Andamento | Encerrados | Todos e filtra registros por status", async () => {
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
          id: "inv-open-101",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0101",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO PARAUAPEBAS",
          requester_person_id: null,
          requester_person_name: null,
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-27",
          closed_at: null,
          status: "IN_PROGRESS" as const,
          is_unified: false,
          material_total: 10,
          material_counted: 5,
          divergent_items: 1,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-27T09:00:00Z",
          updated_at: "2026-11-27T09:00:00Z",
          items_snapshot: [],
        },
        {
          id: "inv-closed-102",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0102",
          depot_id: "dep-p3-2",
          depot_code: "P00273",
          depot_name: "ALMOXARIFADO IMPERATRIZ",
          requester_person_id: null,
          requester_person_name: null,
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-20",
          closed_at: "2026-11-21T10:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 8,
          material_counted: 8,
          divergent_items: 0,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-20T09:00:00Z",
          updated_at: "2026-11-21T10:00:00Z",
          items_snapshot: [],
        },
      ],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });

    render(<SuprimentosInventarioView />);

    await waitFor(() => {
      expect(screen.getByText("INV-0101")).toBeInTheDocument();
    });

    // INV-0102 (CLOSED) fica oculto por padrão porque "Em Andamento" é a pílula ativa
    expect(screen.queryByText("INV-0102")).not.toBeInTheDocument();

    const emAndamentoBtn = screen.getByRole("button", { name: "Em Andamento" });
    const pillGroup = emAndamentoBtn.parentElement!;
    const pills = within(pillGroup).getAllByRole("button");
    expect(pills.map((p) => p.textContent?.trim())).toEqual([
      "Em Andamento",
      "Encerrados",
      "Todos",
    ]);
    expect(emAndamentoBtn.className).toContain("text-primary");

    // Alterna para Encerrados
    await user.click(screen.getByRole("button", { name: "Encerrados" }));
    expect(screen.getByText("INV-0102")).toBeInTheDocument();
    expect(screen.queryByText("INV-0101")).not.toBeInTheDocument();

    // Alterna para Todos
    await user.click(screen.getByRole("button", { name: "Todos" }));
    expect(screen.getByText("INV-0101")).toBeInTheDocument();
    expect(screen.getByText("INV-0102")).toBeInTheDocument();

    getSpy.mockRestore();
  });

  it("exibe 'Ver Todos' no estado vazio quando só existem inventários encerrados e revela a lista ao clicar", async () => {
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
          id: "inv-closed-201",
          workspace_id: "ws-sup-inv-1",
          protocol: "INV-0201",
          depot_id: "dep-p3-1",
          depot_code: "P00306",
          depot_name: "ALMOXARIFADO CENTRAL",
          requester_person_id: null,
          requester_person_name: null,
          responsible_person_id: null,
          responsible_person_name: null,
          inventory_date: "2026-11-18",
          closed_at: "2026-11-18T12:00:00Z",
          status: "CLOSED" as const,
          is_unified: false,
          material_total: 5,
          material_counted: 5,
          divergent_items: 0,
          serial_total: 0,
          serial_counted: 0,
          divergent_serials: 0,
          notes: null,
          created_at: "2026-11-18T09:00:00Z",
          updated_at: "2026-11-18T12:00:00Z",
          items_snapshot: [],
        },
      ],
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockResolvedValue({ data: mockBootstrap });

    render(<SuprimentosInventarioView />);

    await waitFor(() => {
      expect(screen.getByText("Nenhum inventário em andamento")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "Abrir Inventário" })).toBeInTheDocument();

    const verTodosBtn = screen.getByRole("button", { name: "Ver Todos" });
    await user.click(verTodosBtn);

    expect(screen.getByText("INV-0201")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Todos" }).className).toContain("text-primary");

    getSpy.mockRestore();
  });
});
