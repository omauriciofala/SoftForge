import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CompanyView } from "@/features/company/CompanyView";
import { FEATURE_META } from "@/features/company/meta";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWorkspaceState = {
  id: "ws-1",
  name: "Workspace Teste",
  slug: "teste",
  owner_id: "user-owner-1",
  role: "owner" as "owner" | "admin" | "member" | "viewer",
  created_at: "2026-11-20T12:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/workspaces/WorkspaceContext")>();
  return {
    ...actual,
    useWorkspaces: () => ({
      workspaces: [mockWorkspaceState],
      activeWorkspace: mockWorkspaceState,
      isLoading: false,
      hasInitialized: true,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn().mockResolvedValue(undefined),
    }),
    useOptionalWorkspaces: () => ({
      workspaces: [mockWorkspaceState],
      activeWorkspace: mockWorkspaceState,
      isLoading: false,
      hasInitialized: true,
      setActiveWorkspace: vi.fn(),
      createWorkspace: vi.fn(),
      refreshWorkspaces: vi.fn().mockResolvedValue(undefined),
    }),
  };
});

vi.mock("@/core/theme", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/theme")>();
  return {
    ...actual,
    useTheme: () => ({
      activeTheme: null,
      systemThemes: [],
      isLoading: false,
      isThemeReady: true,
      refreshTheme: vi.fn().mockResolvedValue(undefined),
      updateTheme: vi.fn().mockResolvedValue(undefined),
    }),
  };
});

vi.mock("@/core/router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/core/router")>();
  return {
    ...actual,
    useRouter: () => ({
      pathname: "/empresa",
      search: "",
      hash: "",
      segments: ["empresa"],
      navigate: vi.fn(),
    }),
  };
});

const TENANT_PROFILE_MOCK = {
  trade_name: "Rede Pronta",
  legal_name: "Rede Pronta Soluções Ltda",
  cnpj: "12.345.678/0001-90",
  logo_url: "https://cdn.redepronta.com/logo.png",
  login_headline: "Headline Teste",
  login_subtitle: "Subtitulo Teste",
  login_bg_url: null,
  support_email: "suporte@redepronta.com",
  support_phone: "(11) 99999-0000",
  website_url: "https://redepronta.com",
  allow_public_register: false,
  show_docs_link: true,
};

describe("CompanyView (/empresa) — Identidade da Empresa no App SoftForge", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockWorkspaceState.role = "owner";
  });

  afterEach(() => {
    cleanup();
  });

  it("declara metadados Core em Identidade & UI (/empresa, order 105, visível a todos os papéis)", () => {
    expect(FEATURE_META.id).toBe("company");
    expect(FEATURE_META.appId).toBe("core");
    expect(FEATURE_META.slug).toBe("empresa");
    expect(FEATURE_META.order).toBe(105);
    expect(FEATURE_META.showInSidebar).toBe(true);
    expect(FEATURE_META.sidebarSection).toBe("Identidade & UI");
    expect(FEATURE_META.allowedRoles).toBeUndefined();
    expect(FEATURE_META.aliases).toEqual(
      expect.arrayContaining(["empresa", "tenant", "identidade", "personalizacao"])
    );
  });

  it("renderiza /empresa para owner e admin com PageHeader Tabler e salva tenant-profile + slug", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: TENANT_PROFILE_MOCK,
    } as never);
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: { ...mockWorkspaceState, slug: "rdp-novo" },
    } as never);
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockImplementation(async (_url, body) => ({
      data: body,
    }) as never);

    for (const role of ["owner", "admin"] as const) {
      mockWorkspaceState.role = role;
      const { container } = render(<CompanyView />);

      expect(screen.getByRole("heading", { level: 1, name: "Empresa" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
      expect(container.firstElementChild?.className || "").not.toContain("space-y-6");
      expect(screen.queryByText(/Modo somente leitura/i)).toBeNull();

      await waitFor(() => {
        expect(getSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/tenant-profile");
        expect(screen.getByDisplayValue("Rede Pronta")).toBeInTheDocument();
      });

      const tradeInput = screen.getByLabelText("Nome Fantasia / Exibição *");
      expect(tradeInput).not.toBeDisabled();
      expect(screen.getByRole("button", { name: /Enviar Logo/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Salvar" })).toBeInTheDocument();

      if (role === "admin") {
        fireEvent.change(tradeInput, {
          target: { value: "Rede Pronta Atualizada" },
        });
        fireEvent.change(screen.getByLabelText("Slug Curto (`/ws/<slug>/`)"), {
          target: { value: "rdp-novo" },
        });

        fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

        await waitFor(() => {
          expect(patchSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1", {
            slug: "rdp-novo",
          });
          expect(putSpy).toHaveBeenCalledWith(
            "/api/v1/workspaces/ws-1/tenant-profile",
            expect.objectContaining({
              trade_name: "Rede Pronta Atualizada",
              legal_name: "Rede Pronta Soluções Ltda",
              login_headline: "Headline Teste",
              show_docs_link: true,
            })
          );
          expect(
            screen.getByText("Dados institucionais da empresa atualizados.")
          ).toBeInTheDocument();
        });
      }

      cleanup();
      getSpy.mockClear();
    }
  });

  it("exibe modo somente leitura com campos desabilitados e aviso discreto para member e viewer", async () => {
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: TENANT_PROFILE_MOCK,
    } as never);
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({ data: {} } as never);
    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);

    for (const role of ["member", "viewer"] as const) {
      mockWorkspaceState.role = role;
      render(<CompanyView />);

      await waitFor(() => {
        expect(getSpy).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/tenant-profile");
        expect(screen.getByDisplayValue("Rede Pronta")).toBeInTheDocument();
      });

      const notice = screen.getByRole("status");
      expect(notice.textContent).toMatch(/somente leitura/i);
      expect(notice.textContent).toMatch(/administradores e proprietários/i);

      const fieldIds = [
        "company-logo-url",
        "company-trade-name",
        "company-workspace-slug",
        "company-cnpj",
        "company-legal-name",
        "company-support-email",
        "company-support-phone",
        "company-website-url",
      ];
      for (const id of fieldIds) {
        expect(document.getElementById(id)).toBeDisabled();
      }

      expect(screen.queryByRole("button", { name: "Salvar" })).toBeNull();
      expect(screen.queryByRole("button", { name: /Enviar Logo/i })).toBeNull();
      expect(screen.queryByRole("button", { name: "Remover" })).toBeNull();

      const form = document.querySelector("#empresa form")!;
      fireEvent.submit(form);
      expect(patchSpy).not.toHaveBeenCalled();
      expect(putSpy).not.toHaveBeenCalled();

      cleanup();
      getSpy.mockClear();
    }
  });
});
