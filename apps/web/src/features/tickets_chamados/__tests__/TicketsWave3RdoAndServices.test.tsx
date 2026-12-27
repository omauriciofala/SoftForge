import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TicketsAcionamentosView } from "@/features/tickets_acionamentos/TicketsAcionamentosView";
import { PublicRdoPage } from "../PublicRdoPage";
import { TicketsChamadosView } from "../TicketsChamadosView";
import {
  TicketsAppliedService,
  ticketsApi,
  TicketsBootstrapResponse,
  TicketsRdoReportResponse,
} from "../ticketsApi";

const mockWs = {
  id: "ws-wave3-1",
  name: "Workspace Wave 3",
  slug: "ws-wave-3",
  owner_id: "u-1",
  role: "owner" as "owner" | "viewer",
  created_at: "2026-12-01T00:00:00Z",
};

let mockPathname = "/tkt/chamados";
let mockSegments = ["tkt", "chamados"];
const mockNavigate = vi.fn();

vi.mock("@/core/router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/router")>();
  return {
    ...actual,
    RouterProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    useRouter: () => ({
      pathname: mockPathname,
      search: "",
      segments: mockSegments,
      navigate: mockNavigate,
    }),
  };
});

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/auth/AuthContext")>();
  return {
    ...actual,
    AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    useAuth: () => ({
      user: null,
      isLoading: false,
      logout: vi.fn(),
    }),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    hasInitialized: true,
    isLoading: false,
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/features/storage/EntityAttachments", () => ({
  EntityAttachments: ({ entityId }: { entityId: string }) => (
    <div data-testid={`entity-attachments-${entityId}`}>Anexos do Cofre</div>
  ),
}));

function makeBootstrap(): TicketsBootstrapResponse {
  return {
    kpis: {
      tickets_total: 1,
      tickets_open: 0,
      tickets_in_progress: 1,
      tickets_closed: 0,
      tickets_critical: 0,
      tasks_total: 0,
      tasks_open: 0,
      tasks_in_progress: 0,
      tasks_completed: 0,
      occurs_total: 1,
      occurs_mobilized: 0,
      occurs_displaced: 0,
      occurs_resolving: 1,
      occurs_closed: 0,
    },
    categories: [],
    segments: [
      {
        id: "seg-1",
        workspace_id: mockWs.id,
        code: "SEG-BB",
        name: "Backbone",
        category_type: "BACKBONE",
        sla_hours: 4,
        is_active: true,
        description: null,
        created_at: "2026-12-20T00:00:00Z",
        updated_at: "2026-12-20T00:00:00Z",
      },
    ],
    channels: [
      {
        id: "ch-1",
        workspace_id: mockWs.id,
        code: "CH-NOC",
        name: "NOC",
        default_sla_hours: 4,
        is_active: true,
        description: null,
        created_at: "2026-12-20T00:00:00Z",
        updated_at: "2026-12-20T00:00:00Z",
      },
    ],
    status_configs: [],
    task_templates: [],
    evidence_classifications: [
      {
        id: "ec-1",
        workspace_id: mockWs.id,
        name: "Depois do Reparo",
        color: "#16A34A",
        icon: "camera",
        sort_order: 1,
        is_active: true,
        legacy_id: null,
        created_at: "2026-12-20T00:00:00Z",
        updated_at: "2026-12-20T00:00:00Z",
      },
    ],
    tickets: [
      {
        id: "tck-1",
        workspace_id: mockWs.id,
        protocol: "CHM-2026-0001",
        access_code: "RDO88991",
        title: "Rompimento Fibra Trecho Norte",
        description: "Atenuação crítica no enlace",
        status: "IN_PROGRESS",
        priority: "HIGH",
        segment_id: "seg-1",
        segment_name: "Backbone",
        channel_id: "ch-1",
        channel_name: "NOC",
        customer_person_id: null,
        customer_name: "Operadora Alfa",
        requester_person_id: "pes-req-1",
        requester_name: "Algar Telecom",
        assigned_person_id: null,
        assigned_name: null,
        pop_a_point_id: "pt-a",
        pop_a_point_name: "POP Pampulha Core",
        pop_b_point_id: "pt-b",
        pop_b_point_name: "POP Betim Borda",
        city: "Belo Horizonte",
        state: "MG",
        address: "Av. Antônio Carlos, 1000",
        gps_lat: "-19.9167",
        gps_lng: "-43.9345",
        facility_type: "FIBRA",
        equipment_label: "OLT-01",
        interface_label: "PON 0/1/1",
        rfo_reason: "Descarga atmosférica",
        rfo_cause: "Cabo rompido no vão 14",
        rfo_tasks: "Lançamento de 150m e 12 fusões",
        rfo_date_start: null,
        rfo_date_end: null,
        rfo_date_validated: null,
        closing_description: "Link normalizado em -16.8 dBm",
        external_protocols: { ofs_id: "OFS-771" },
        sla_due_at: "2026-12-22T18:00:00Z",
        closed_at: null,
        created_by_name: "Operador",
        notes: "Acompanhamento NOC",
        legacy_id: null,
        legacy_uuid: null,
        occurs_count: 1,
        tasks_count: 0,
        applied_services_count: 1,
        applied_services_total_company: 360,
        applied_services_total_worker: 180,
        attachments_count: 1,
        timeline: [
          {
            id: "ev-1",
            workspace_id: mockWs.id,
            ticket_id: "tck-1",
            field_occur_id: null,
            task_id: null,
            event_type: "COMMENT",
            author_name: "Carlos NOC",
            message: "Nota confidencial de custo",
            is_internal: true,
            evidence_classification_id: "ec-1",
            evidence_classification_name: "Depois do Reparo",
            evidence_classification_color: "#16A34A",
            attachments: [
              {
                id: "att-1",
                filename: "caixa_vedada.jpg",
                content_type: "image/jpeg",
                url: "/api/v1/storage/files/f-1/download",
              },
            ],
            metadata_json: {},
            created_at: "2026-12-22T12:00:00Z",
          },
        ],
        created_at: "2026-12-22T10:00:00Z",
        updated_at: "2026-12-22T12:00:00Z",
      },
    ],
    tasks: [],
    field_occurs: [
      {
        id: "occ-1",
        workspace_id: mockWs.id,
        protocol: "ACI-2026-0001",
        access_code: "OCC12345",
        ticket_id: "tck-1",
        ticket_protocol: "CHM-2026-0001",
        title: "Emenda Emergencial Trecho Norte",
        description: "Fusão de 12 fibras",
        stage: "RESOLVING",
        priority: "HIGH",
        technician_person_id: "pes-tec-1",
        technician_name: "João Emenda",
        depot_id: null,
        depot_name: null,
        segment_id: "seg-1",
        segment_name: "Backbone",
        city: "Belo Horizonte",
        state: "MG",
        address: "BR-040 KM 512",
        is_fast_dispatch: true,
        mobilized_at: "2026-12-22T10:30:00Z",
        displaced_at: "2026-12-22T10:45:00Z",
        arrived_at: "2026-12-22T11:20:00Z",
        closed_at: null,
        cancel_reason: null,
        applied_materials: [],
        worker_allocations: [
          {
            worker_name: "João Emenda",
            role: "Emendador Líder",
            km_start: 10200,
            km_end: 10248,
            km_total: 48,
            value: 240.5,
          },
        ],
        rfo_summary: "Caixa CEO aberta para readequação",
        legacy_id: null,
        legacy_uuid: null,
        timeline: [
          {
            id: "occ-ev-1",
            workspace_id: mockWs.id,
            ticket_id: "tck-1",
            field_occur_id: "occ-1",
            task_id: null,
            event_type: "COMMENT",
            author_name: "João Emenda",
            message: "Equipe posicionada na caixa CEO-09",
            is_internal: false,
            evidence_classification_id: null,
            evidence_classification_name: null,
            evidence_classification_color: null,
            attachments: [],
            metadata_json: {},
            created_at: "2026-12-22T11:25:00Z",
          },
        ],
        created_at: "2026-12-22T10:30:00Z",
        updated_at: "2026-12-22T11:25:00Z",
      },
    ],
    persons: [
      {
        id: "pes-req-1",
        name: "Algar Telecom",
        is_requester: true,
      },
      {
        id: "pes-tec-1",
        name: "João Emenda",
        is_requester: false,
      },
    ],
    depots: [],
    materials: [],
    pop_points: [
      {
        id: "pt-a",
        name: "POP Pampulha Core",
        subtitle: "Belo Horizonte/MG",
        requester_person_id: "pes-req-1",
      },
      {
        id: "pt-b",
        name: "POP Betim Borda",
        subtitle: "Betim/MG",
        requester_person_id: "pes-req-1",
      },
    ],
    lpu_services: [
      {
        id: "lpu-1",
        name: "LPU-FUSAO — Fusão de Fibra Óptica",
        subtitle: "Empresa: R$ 120.00 | Técnico: R$ 60.00",
        extra: {
          code: "LPU-FUSAO",
          unit_price: 120,
          worker_price: 60,
        },
      },
    ],
  };
}

function makeRdoReport(isPublic: boolean): TicketsRdoReportResponse {
  const boot = makeBootstrap();
  return {
    ticket: boot.tickets[0],
    occurs: boot.field_occurs,
    tasks: [],
    timeline: isPublic ? [] : boot.tickets[0].timeline,
    applied_services: [
      {
        id: "as-1",
        workspace_id: mockWs.id,
        ticket_id: "tck-1",
        service_id: "lpu-1",
        service_name: "Fusão de Fibra Óptica",
        technician_person_id: "pes-tec-1",
        technician_name: "João Emenda",
        service_code: "LPU-FUSAO",
        service_description: "Fusão de Fibra Óptica",
        quantity: 3,
        company_price: 120,
        worker_price: 60,
        total_company: 360,
        total_worker: 180,
        is_cable_launch: false,
        add_worker: true,
        legacy_id: null,
        created_at: "2026-12-22T12:00:00Z",
        updated_at: "2026-12-22T12:00:00Z",
      },
    ],
    materials: [
      {
        material_id: "mat-1",
        code: "MAT-CEO",
        name: "Caixa de Emenda Óptica 24FO",
        quantity: 1,
        serial_number: "SN-2026-90",
        notes: "Substituição preventiva",
        occur_protocol: "ACI-2026-0001",
        applied_at: "2026-12-22T11:40:00Z",
      },
    ],
    attachments: [
      {
        id: "att-rdo-1",
        filename: "otdr_final.pdf",
        content_type: "application/pdf",
        file_size_bytes: 2048,
        url: isPublic ? "/api/v1/storage/share/tok-pub/download" : "/api/v1/storage/files/f-2/download",
        source: "storage",
        caption: "Laudo OTDR pós-fusão",
        sender_name: "NOC",
        occurred_at: "2026-12-22T12:05:00Z",
        evidence_classification_name: "Depois do Reparo",
        evidence_classification_color: "#16A34A",
      },
    ],
    total_company_services: 360,
    total_worker_services: 180,
    is_public_view: isPublic,
    generated_at: "2026-12-22T12:10:00Z",
  };
}

describe("Tickets Onda 3 — Timeline, Serviços LPU, RDO, Acionamentos e Rota Pública", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockWs.role = "owner";
    mockPathname = "/tkt/chamados";
    mockSegments = ["tkt", "chamados"];
    mockNavigate.mockClear();
  });

  it("esconde do Leitor as ações de escrita e mantém a consulta", async () => {
    mockWs.role = "viewer";
    vi.spyOn(ticketsApi, "getBootstrap").mockResolvedValue(makeBootstrap());
    render(<TicketsChamadosView />);

    const [rowMenu] = await screen.findAllByRole("button", { name: "Ações do registro" });
    expect(screen.queryByRole("button", { name: "Novo Chamado" })).not.toBeInTheDocument();
    fireEvent.click(rowMenu);
    expect(await screen.findByText("Linha do Tempo & Eventos")).toBeInTheDocument();
    expect(screen.queryByText("Editar Chamado")).not.toBeInTheDocument();
    expect(screen.queryByText("Excluir Chamado")).not.toBeInTheDocument();
  });

  it("exibe abas Chat/Timeline (badge Interno + Classificação), Serviços LPU (auto-preenchimento) e RDO em TicketsChamadosView", async () => {
    const user = userEvent.setup();
    const servicesState: TicketsAppliedService[] = makeRdoReport(false).applied_services;

    vi.spyOn(ticketsApi, "getBootstrap").mockResolvedValue(makeBootstrap());
    const addTimelineSpy = vi.spyOn(ticketsApi, "addTimelineEvent").mockResolvedValue({
      id: "ev-2",
      workspace_id: mockWs.id,
      ticket_id: "tck-1",
      field_occur_id: null,
      task_id: null,
      event_type: "COMMENT",
      author_name: "Operador",
      message: "Observação interna validada",
      is_internal: true,
      evidence_classification_id: "ec-1",
      evidence_classification_name: "Depois do Reparo",
      evidence_classification_color: "#16A34A",
      attachments: [],
      metadata_json: {},
      created_at: "2026-12-22T12:30:00Z",
    });
    vi.spyOn(ticketsApi, "listAppliedServices").mockImplementation(async () => [...servicesState]);
    const createServiceSpy = vi
      .spyOn(ticketsApi, "createAppliedService")
      .mockImplementation(async (_ws, _tck, payload) => {
        const created: TicketsAppliedService = {
          id: "as-2",
          workspace_id: mockWs.id,
          ticket_id: "tck-1",
          service_id: payload.service_id ?? null,
          service_name: "Fusão de Fibra Óptica",
          technician_person_id: payload.technician_person_id ?? null,
          technician_name: payload.technician_person_id === "pes-tec-1" ? "João Emenda" : null,
          service_code: payload.service_code ?? null,
          service_description: payload.service_description || "Serviço LPU",
          quantity: payload.quantity,
          company_price: payload.company_price ?? 0,
          worker_price: payload.worker_price ?? 0,
          total_company: (payload.quantity || 0) * (payload.company_price ?? 0),
          total_worker: payload.add_worker === false ? 0 : (payload.quantity || 0) * (payload.worker_price ?? 0),
          is_cable_launch: Boolean(payload.is_cable_launch),
          add_worker: payload.add_worker ?? true,
          legacy_id: null,
          created_at: "2026-12-22T12:35:00Z",
          updated_at: "2026-12-22T12:35:00Z",
        };
        servicesState.push(created);
        return created;
      });
    const rdoSpy = vi.spyOn(ticketsApi, "getTicketRdo").mockResolvedValue(makeRdoReport(false));

    render(<TicketsChamadosView />);

    // Abre detalhes clicando no protocolo
    const protoBtn = await screen.findByRole("button", { name: "CHM-2026-0001" });
    await user.click(protoBtn);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Interno")).toBeInTheDocument();
    expect(within(dialog).getByText("Depois do Reparo")).toBeInTheDocument();
    expect(within(dialog).getByText("Nota confidencial de custo")).toBeInTheDocument();
    expect(within(dialog).getByText("caixa_vedada.jpg")).toBeInTheDocument();

    // Posta nova mensagem com Nota Interna ativada
    await user.click(within(dialog).getByRole("switch", { name: /Nota Interna/i }));
    await user.type(
      within(dialog).getByPlaceholderText(/Adicionar apontamento técnico/i),
      "Observação interna validada"
    );
    await user.click(within(dialog).getByRole("button", { name: "Registrar" }));

    await waitFor(() => {
      expect(addTimelineSpy).toHaveBeenCalledWith(mockWs.id, "tck-1", {
        event_type: "COMMENT",
        message: "Observação interna validada",
        is_internal: true,
        evidence_classification_id: null,
      });
    });

    // Muda para aba Serviços LPU
    await user.click(within(dialog).getByRole("button", { name: /Serviços LPU/i }));
    expect(await within(dialog).findByText("Fusão de Fibra Óptica")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: /Adicionar Serviço/i }));
    const dialogs = screen.getAllByRole("dialog");
    const serviceDialog = dialogs[dialogs.length - 1];

    // Seleciona item LPU para auto-preencher
    await user.click(within(serviceDialog).getAllByRole("combobox")[0]);
    await user.click(await screen.findByText("LPU-FUSAO — Fusão de Fibra Óptica"));
    expect(within(serviceDialog).getByDisplayValue("LPU-FUSAO")).toBeInTheDocument();
    expect(within(serviceDialog).getByDisplayValue("120")).toBeInTheDocument();

    // Seleciona Técnico/Colaborador do Cadastro Único de Pessoas
    await user.click(within(serviceDialog).getAllByRole("combobox")[1]);
    await user.click(await screen.findByText("João Emenda"));

    await user.click(within(serviceDialog).getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(createServiceSpy).toHaveBeenCalledWith(
        mockWs.id,
        "tck-1",
        expect.objectContaining({
          service_id: "lpu-1",
          technician_person_id: "pes-tec-1",
          service_code: "LPU-FUSAO",
          company_price: 120,
          worker_price: 60,
        })
      );
    });

    // Muda para aba RDO / RFO & Anexos
    await user.click(within(dialog).getByRole("button", { name: /RDO \/ RFO & Anexos/i }));
    await waitFor(() => {
      expect(rdoSpy).toHaveBeenCalledWith(mockWs.id, "tck-1");
    });

    expect(await within(dialog).findByText("POP Pampulha Core")).toBeInTheDocument();
    expect(within(dialog).getByText("POP Betim Borda")).toBeInTheDocument();
    expect(within(dialog).getByText("Descarga atmosférica")).toBeInTheDocument();
    expect(within(dialog).getByText("Caixa de Emenda Óptica 24FO")).toBeInTheDocument();
    expect(within(dialog).getByText("otdr_final.pdf")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /Imprimir \/ Salvar PDF/i })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /Copiar Link Público RDO/i })).toBeInTheDocument();
  });

  it("exibe worker_allocations e permite postar timeline em TicketsAcionamentosView", async () => {
    vi.spyOn(ticketsApi, "getBootstrap").mockResolvedValue(makeBootstrap());
    const occurTlSpy = vi.spyOn(ticketsApi, "addOccurTimelineEvent").mockResolvedValue({
      id: "occ-ev-2",
      workspace_id: mockWs.id,
      ticket_id: "tck-1",
      field_occur_id: "occ-1",
      task_id: null,
      event_type: "COMMENT",
      author_name: "Operador",
      message: "Fusão 6 de 12 concluída",
      is_internal: false,
      evidence_classification_id: null,
      evidence_classification_name: null,
      evidence_classification_color: null,
      attachments: [],
      metadata_json: {},
      created_at: "2026-12-22T12:40:00Z",
    });

    render(<TicketsAcionamentosView />);

    const protoBtn = await screen.findByText("ACI-2026-0001");
    fireEvent.click(protoBtn);

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Equipe posicionada na caixa CEO-09")).toBeInTheDocument();

    // Posta mensagem na timeline do acionamento
    const input = within(dialog).getByPlaceholderText(/Registrar apontamento de campo/i);
    fireEvent.change(input, { target: { value: "Fusão 6 de 12 concluída" } });
    const submitBtn = within(dialog).getByRole("button", { name: "Registrar" });
    fireEvent.submit(submitBtn.closest("form")!);

    expect(occurTlSpy).toHaveBeenCalledWith(mockWs.id, "occ-1", {
      event_type: "COMMENT",
      message: "Fusão 6 de 12 concluída",
      is_internal: false,
      evidence_classification_id: null,
    });

    // Muda para aba Equipe / Alocações
    fireEvent.click(within(dialog).getByRole("button", { name: /Equipe \/ Alocações/i }));
    expect(within(dialog).getByText("João Emenda")).toBeInTheDocument();
    expect(within(dialog).getByText("10200")).toBeInTheDocument();
    expect(within(dialog).getByText("10248")).toBeInTheDocument();
    expect(within(dialog).getByText("48 km")).toBeInTheDocument();
    expect(within(dialog).getByText(/240,50/)).toBeInTheDocument();
  });

  it("renderiza PublicRdoPage e rota pública /rdo/:accessCode em App sem exigir login", async () => {
    const { App } = await import("@/App");
    const pubSpy = vi
      .spyOn(ticketsApi, "getPublicTicketRdo")
      .mockResolvedValue(makeRdoReport(true));
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});

    const user = userEvent.setup();
    render(<PublicRdoPage accessCode="RDO88991" />);

    await waitFor(() => {
      expect(pubSpy).toHaveBeenCalledWith("RDO88991");
    });

    expect(await screen.findByText("CHM-2026-0001")).toBeInTheDocument();
    expect(screen.getByText("POP Pampulha Core")).toBeInTheDocument();
    expect(screen.getByText("otdr_final.pdf")).toBeInTheDocument();
    expect(screen.queryByText("Nota confidencial de custo")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Imprimir \/ Salvar PDF/i }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    // Testa roteamento direto em App.tsx sem usuário autenticado
    mockPathname = "/rdo/RDO88991";
    mockSegments = ["rdo", "RDO88991"];
    render(<App />);
    expect(await screen.findAllByText("Relatório Diário de Obra (RDO)")).not.toHaveLength(0);
  });
});
