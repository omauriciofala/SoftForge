import { beforeEach, describe, expect, it, vi } from "vitest";

const mockGet = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: { get: (...args: unknown[]) => mockGet(...args) },
}));

import { fetchDefaultProjectId, fetchWorkspaceProjects } from "../solicitacoesApi";

describe("solicitacoesApi", () => {
  beforeEach(() => mockGet.mockReset());

  it("ordena projetos em ordem alfabética", async () => {
    mockGet.mockResolvedValue({
      data: {
        items: [
          { id: "3", name: "rdo" },
          { id: "1", name: "Carroz" },
          { id: "2", name: "Ávila" },
        ],
      },
    });
    const projects = await fetchWorkspaceProjects("ws-1");
    expect(projects.map((p) => p.name)).toEqual(["Ávila", "Carroz", "rdo"]);
  });

  it("lê o projeto padrão dos parâmetros do módulo", async () => {
    mockGet.mockResolvedValue({ data: { custom_params: { default_project_id: "p-9" } } });
    await expect(fetchDefaultProjectId("ws-1")).resolves.toBe("p-9");
    expect(mockGet).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/slices/solicitacoes/settings");
  });

  it("retorna null sem projeto padrão", async () => {
    mockGet.mockResolvedValue({ data: { custom_params: {} } });
    await expect(fetchDefaultProjectId("ws-1")).resolves.toBeNull();
  });
});
