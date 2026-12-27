import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { AuthForms } from "../AuthForms";

const login = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({ pathname: "/login", search: "", segments: ["login"], navigate: vi.fn() }),
  updateDocumentFavicon: vi.fn(),
  updateDocumentTitle: vi.fn(),
}));

vi.mock("../AuthContext", () => ({
  useAuth: () => ({ login, logout: vi.fn(), user: null, isAuthenticated: false }),
}));

const DEV_USERS = [
  { role: "owner", name: "Dono", description: "Controle total da área" },
  { role: "viewer", name: "Leitor", description: "Só consulta" },
];

describe("Entrada sem senha por papel na stack de desenvolvimento", () => {
  let get: MockInstance;
  let post: MockInstance;

  beforeEach(() => {
    get = vi.spyOn(AXIOS_INSTANCE, "get");
    post = vi.spyOn(AXIOS_INSTANCE, "post");
    window.localStorage.clear();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    get.mockImplementation(async (url: string) => {
      if (url.endsWith("/dev/users")) return { data: DEV_USERS };
      if (url.endsWith("/auth/me")) return { data: { id: "1", email: "leitor@example.com" } };
      return { data: {} };
    });
    post.mockResolvedValue({ data: { access_token: "token-de-teste" } });
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("não mostra o aviso nem o menu, e não consulta a lista, sem a flag", async () => {
    vi.stubEnv("VITE_SOFTFORGE_STACK", "");
    render(<AuthForms />);
    await screen.findByRole("button", { name: "Entrar na Plataforma" });
    expect(screen.queryByText("Versão de Desenvolvimento")).toBeNull();
    expect(screen.queryByRole("button", { name: "Escolher usuário de teste" })).toBeNull();
    expect(get.mock.calls.some(([url]) => String(url).includes("/dev/"))).toBe(false);
  });

  it("entra com um clique no papel escolhido, com a flag", async () => {
    vi.stubEnv("VITE_SOFTFORGE_STACK", "development");
    render(<AuthForms />);
    await userEvent.click(await screen.findByRole("button", { name: "Escolher usuário de teste" }));
    await userEvent.click(screen.getByRole("button", { name: "Entrar como Leitor" }));
    await waitFor(() => expect(login).toHaveBeenCalledWith("token-de-teste", expect.anything()));
    expect(post).toHaveBeenCalledWith("/api/v1/auth/dev/login", { role: "viewer" });
    expect(screen.getByText("Versão de Desenvolvimento")).toBeTruthy();
  });
});
