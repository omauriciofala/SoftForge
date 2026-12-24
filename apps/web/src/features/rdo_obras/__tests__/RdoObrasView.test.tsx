import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Workspace } from "@/features/workspaces/WorkspaceContext";
import {
  getFeatureBasePath,
  getRegisteredApps,
  parseAppRouteSegments,
} from "@/features/registry";
import { writeSessionAppTabs } from "@/core/router";
import {
  getRdoSatelliteUrl,
  rdoObrasApi,
  type RdoErpOverview,
  type RdoObraItem,
  type RdoPessoaItem,
  type RdoWhatsappGrupoOption,
} from "../rdoObrasApi";
import { RdoObrasView } from "../RdoObrasView";

const WS_RDP: Workspace = {
  id: "ws-rdp",
  name: "Rede Pronta",
  slug: "rdp",
  owner_id: "owner-1",
  role: "owner",
  allowed_modules: null,
  created_at: "2026-12-24T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", async () => {
  const actual = await vi.importActual<
    typeof import("@/features/workspaces/WorkspaceContext")
  >("@/features/workspaces/WorkspaceContext");
  return {
    ...actual,
    useWorkspaces: () => ({
      workspaces: [WS_RDP],
      activeWorkspace: WS_RDP,
      isLoading: false,
      hasInitialized: true,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn(),
    }),
  };
});

const MOCK_OVERVIEW: RdoErpOverview = {
  workspace_id: "ws-rdp",
  workspace_slug: "rdp",
  total_obras: 3,
  obras_ativas: 2,
  total_dias_rdo: 145,
  total_elementos: 420,
  elementos_conciliados: 350,
  elementos_pendentes: 52,
  elementos_reprovados: 18,
  total_fusoes: 2840,
  total_metros_lancamento: 19250,
  total_evidencias: 14319,
  pendencias_abertas: 9,
  prestadores_ativos: 14,
  total_prestadores: 15,
  grupos_whatsapp_vinculados: 1,
};

const MOCK_OBRAS: RdoObraItem[] = [
  {
    id: "obra-1",
    nome: "Dom Eliseu FTTH",
    codigo_projeto: "PRJ-DE-01",
    eps: "V.tal PA",
    codigo_deposito: "DEP-01",
    ticket_padrao: "TKT-900",
    ativa: true,
    data_inicio: "2026-08-01",
    data_termino: null,
    total_dias_rdo: 92,
    total_elementos: 280,
    total_elementos_conciliados: 240,
    total_elementos_reprovados: 10,
    total_evidencias: 9100,
    meses_disponiveis: [{ ano: 2026, mes: 12, label: "12/2026" }],
  },
  {
    id: "obra-2",
    nome: "Paragominas Backbone",
    codigo_projeto: "PRJ-PG-02",
    eps: "V.tal PA",
    codigo_deposito: "DEP-02",
    ticket_padrao: null,
    ativa: true,
    data_inicio: "2026-10-10",
    data_termino: null,
    total_dias_rdo: 53,
    total_elementos: 140,
    total_elementos_conciliados: 110,
    total_elementos_reprovados: 8,
    total_evidencias: 5219,
    meses_disponiveis: [{ ano: 2026, mes: 12, label: "12/2026" }],
  },
];

const MOCK_PESSOAS: RdoPessoaItem[] = [
  {
    id: "prof-1",
    user_id: "usr-1",
    person_id: "per-1",
    nome_civil: "Carlos Eduardo Silva",
    apelido_rdo: "Carlos Fusão",
    email: "carlos@prestador.local",
    login_alias: "carlos.fusao",
    whatsapp: "94991234567",
    ativo: true,
    obras: [{ obra_id: "obra-1", obra_nome: "Dom Eliseu FTTH" }],
    grupos: [
      {
        id: "grp-link-1",
        obra_id: "obra-1",
        obra_nome: "Dom Eliseu FTTH",
        secao: "fusao",
        group_jid: "12036300111222@g.us",
        group_name: "Fusão Dom Eliseu — Equipe 01",
        instance_name: "M&M Representações",
        ativo: true,
      },
    ],
  },
  {
    id: "prof-2",
    user_id: "usr-2",
    person_id: "per-2",
    nome_civil: "Marcos Antonio Lima",
    apelido_rdo: "Marcos Lançamento",
    email: "marcos@prestador.local",
    login_alias: "marcos.lanc",
    whatsapp: "94998887766",
    ativo: false,
    obras: [{ obra_id: "obra-2", obra_nome: "Paragominas Backbone" }],
    grupos: [],
  },
];

const MOCK_WHATSAPP_GRUPOS: RdoWhatsappGrupoOption[] = [
  {
    group_jid: "12036300111222@g.us",
    group_name: "Fusão Dom Eliseu — Equipe 01",
    instance_name: "M&M Representações",
    participant_count: 12,
    is_monitored: true,
    source: "whatsapp",
  },
  {
    group_jid: "12036300999888@g.us",
    group_name: "Lançamento Paragominas — Campo",
    instance_name: "M&M Representações",
    participant_count: 8,
    is_monitored: true,
    source: "whatsapp",
  },
];

describe("RdoObrasView — Slice Obras & RDO no App Tickets (/tkt/obras)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(rdoObrasApi, "getOverview").mockResolvedValue(MOCK_OVERVIEW);
    vi.spyOn(rdoObrasApi, "listObras").mockResolvedValue(MOCK_OBRAS);
    vi.spyOn(rdoObrasApi, "listPessoas").mockResolvedValue(MOCK_PESSOAS);
    vi.spyOn(rdoObrasApi, "listWhatsappGrupos").mockResolvedValue(MOCK_WHATSAPP_GRUPOS);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("remove o App obras do catálogo, registra rdo_obras em /tkt/obras no App Tickets e preserva /rdo/:accessCode", () => {
    const apps = getRegisteredApps();
    const obrasApp = apps.find((a) => a.id === "obras");
    expect(obrasApp).toBeUndefined();

    const ticketsApp = apps.find((a) => a.id === "tickets");
    expect(ticketsApp).toBeDefined();
    expect(ticketsApp?.slug).toBe("tkt");
    expect(ticketsApp?.defaultPath).toBe("/tkt/chamados");

    const rdoFeature = ticketsApp?.features.find((f) => f.id === "rdo_obras");
    expect(rdoFeature).toBeDefined();
    expect(rdoFeature?.appId).toBe("tickets");
    expect(rdoFeature?.slug).toBe("obras");
    expect(rdoFeature?.label).toBe("Obras & RDO");
    expect(rdoFeature?.order).toBe(40);
    expect(rdoFeature?.showInSidebar).toBe(true);
    expect(rdoFeature?.sidebarSection).toBeUndefined();
    expect(getFeatureBasePath(rdoFeature!)).toBe("/tkt/obras");

    const parsedTktObras = parseAppRouteSegments(["tkt", "obras"], apps);
    expect(parsedTktObras.isAppRoute).toBe(true);
    expect(parsedTktObras.matchedApp?.id).toBe("tickets");
    expect(parsedTktObras.sliceSegment).toBe("obras");

    const parsedLegacyObras = parseAppRouteSegments(["obras"], apps);
    expect(parsedLegacyObras.isAppRoute).toBe(false);
    expect(parsedLegacyObras.matchedApp).toBeUndefined();

    const parsedPublicRdo = parseAppRouteSegments(["rdo", "ABC-123"], apps);
    expect(parsedPublicRdo.isAppRoute).toBe(false);
    expect(parsedPublicRdo.matchedApp).toBeUndefined();

    const sanitizedTabs = writeSessionAppTabs(
      [
        { app_id: "obras", last_path: "/obras/painel" },
        { app_id: "tickets", last_path: "/tkt/obras" },
      ],
      false
    );
    expect(sanitizedTabs).toEqual([{ app_id: "tickets", last_path: "/tkt/obras" }]);
  });

  it("resolve URL do satélite operacional para dev2-rdo em dev/dev2/localhost e rdo.redepronta.com em produção", () => {
    const originalLocation = window.location;
    const setHost = (hostname: string) => {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: { hostname, protocol: "https:", href: `https://${hostname}/` },
      });
    };

    try {
      setHost("dev-sf.redepronta.com");
      expect(getRdoSatelliteUrl()).toBe("https://dev2-rdo.redepronta.com");

      setHost("dev2-sf.redepronta.com");
      expect(getRdoSatelliteUrl()).toBe("https://dev2-rdo.redepronta.com");

      setHost("localhost");
      expect(getRdoSatelliteUrl()).toBe("https://dev2-rdo.redepronta.com");

      setHost("sf.redepronta.com");
      expect(getRdoSatelliteUrl()).toBe("https://rdo.redepronta.com");
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });

  it("renderiza KPIs consolidados multi-obra e botão Abrir Operação RDO", async () => {
    render(<RdoObrasView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("Dom Eliseu FTTH")).toBeInTheDocument();
    });

    expect(screen.getByText("Obras & RDO — Rede Pronta")).toBeInTheDocument();
    expect(screen.getByText("Obras Ativas")).toBeInTheDocument();
    expect(screen.getByText("Dias RDO Lançados")).toBeInTheDocument();
    expect(screen.getByText("145")).toBeInTheDocument();
    expect(screen.getByText("350 conciliados")).toBeInTheDocument();
    expect(screen.getByText("52 pendentes • 18 reprovados")).toBeInTheDocument();
    expect(screen.getByText("2.840")).toBeInTheDocument();
    expect(screen.getByText("Pendências Abertas")).toBeInTheDocument();
    expect(screen.getByText("9")).toBeInTheDocument();
    expect(screen.getByText("Prestadores Ativos")).toBeInTheDocument();
    expect(screen.getByText("14")).toBeInTheDocument();

    const openLink = screen.getByRole("link", { name: /Abrir Operação RDO/i });
    expect(openLink).toHaveAttribute("href", "https://dev2-rdo.redepronta.com");
    expect(openLink).toHaveAttribute("target", "_blank");
  });

  it("permite gerenciar governança de grupos WhatsApp (@g.us) vinculando e desvinculando grupos", async () => {
    const spyAdd = vi.spyOn(rdoObrasApi, "addPessoaGrupo").mockResolvedValue({
      id: "grp-link-2",
      obra_id: "obra-2",
      obra_nome: "Paragominas Backbone",
      secao: "lancamento",
      group_jid: "12036300999888@g.us",
      group_name: "Lançamento Paragominas — Campo",
      instance_name: "M&M Representações",
      ativo: true,
    });
    const spyRemove = vi
      .spyOn(rdoObrasApi, "removePessoaGrupo")
      .mockResolvedValue({ ok: true, id: "grp-link-1" });

    render(<RdoObrasView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("Dom Eliseu FTTH")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Governança de Grupos WhatsApp/i }));

    expect(screen.getByText("Fusão Dom Eliseu — Equipe 01")).toBeInTheDocument();
    expect(screen.getByText("12036300111222@g.us")).toBeInTheDocument();
    expect(screen.getAllByText("M&M Representações").length).toBeGreaterThanOrEqual(1);

    // Abrir modal e vincular novo grupo
    fireEvent.click(screen.getByRole("button", { name: /^Vincular Grupo$/i }));

    fireEvent.change(screen.getByLabelText("Prestador RDO"), {
      target: { value: "prof-2" },
    });
    fireEvent.change(screen.getByLabelText("Obra"), {
      target: { value: "obra-2" },
    });
    fireEvent.change(screen.getByLabelText("Seção RDO"), {
      target: { value: "lancamento" },
    });
    fireEvent.change(screen.getByLabelText("Grupo WhatsApp"), {
      target: { value: "12036300999888@g.us" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Confirmar Vínculo/i }));

    await waitFor(() => {
      expect(spyAdd).toHaveBeenCalledWith(
        "prof-2",
        {
          obra_id: "obra-2",
          secao: "lancamento",
          group_jid: "12036300999888@g.us",
          group_name: "Lançamento Paragominas — Campo",
          instance_name: "M&M Representações",
          ativo: true,
        },
        "rdp"
      );
    });

    // Desvincular grupo existente
    fireEvent.click(screen.getByRole("button", { name: /Desvincular/i }));

    await waitFor(() => {
      expect(spyRemove).toHaveBeenCalledWith("prof-1", "grp-link-1", "rdp");
    });
  });

  it("exibe aba Equipe & Prestadores com status Zero-Member e obras vinculadas", async () => {
    render(<RdoObrasView hideSliceSettings />);

    await waitFor(() => {
      expect(screen.getByText("Dom Eliseu FTTH")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Equipe & Prestadores/i }));

    expect(screen.getByText("Carlos Eduardo Silva")).toBeInTheDocument();
    expect(screen.getByText("Marcos Antonio Lima")).toBeInTheDocument();
    expect(screen.getAllByText("Zero-Member").length).toBe(2);
    expect(screen.getByText("carlos.fusao")).toBeInTheDocument();
    expect(screen.getByText("94991234567")).toBeInTheDocument();
    expect(screen.getByText("Dom Eliseu FTTH")).toBeInTheDocument();
    expect(screen.getByText("Paragominas Backbone")).toBeInTheDocument();
  });
});
