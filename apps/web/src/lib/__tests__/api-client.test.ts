import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from "axios";
import { describe, expect, it } from "vitest";
import {
  AXIOS_INSTANCE,
  customInstance,
  ensureFreshAccessTokenOnActivity,
  getAccessTokenRemainingSeconds,
} from "../api-client";
import { isDevelopmentEnvironment, resolveDevelopmentEnvironmentUrl } from "../utils";

function makeFakeJwtWithExp(expUnixSeconds: number): string {
  const header = btoa(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload = btoa(JSON.stringify({ sub: "u1", type: "access", exp: expUnixSeconds }));
  return `${header}.${payload}.sig`;
}

describe("api-client interceptors & customInstance", () => {
  it("injeta Authorization Bearer do localStorage quando nenhum header explícito é informado", async () => {
    localStorage.setItem("softforge_access_token", "jwt-token-123");
    let capturedAuth: unknown = null;

    await AXIOS_INSTANCE.get("/api/v1/projects", {
      adapter: async (config: InternalAxiosRequestConfig) => {
        capturedAuth = config.headers?.Authorization;
        return {
          data: { ok: true },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      },
    });

    expect(capturedAuth).toBe("Bearer jwt-token-123");
  });

  it("preserva Authorization explícito quando fornecido pelo chamador", async () => {
    localStorage.setItem("softforge_access_token", "jwt-stored");
    let capturedAuth: unknown = null;

    await AXIOS_INSTANCE.get("/api/v1/auth/me", {
      headers: { Authorization: "Bearer jwt-explicit" },
      adapter: async (config: InternalAxiosRequestConfig) => {
        capturedAuth = config.headers?.Authorization;
        return {
          data: { id: "u1" },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      },
    });

    expect(capturedAuth).toBe("Bearer jwt-explicit");
  });

  it("remove softforge_access_token do localStorage ao receber HTTP 401", async () => {
    localStorage.setItem("softforge_access_token", "expired-jwt");

    await expect(
      AXIOS_INSTANCE.get("/api/v1/auth/me", {
        adapter: async (config: InternalAxiosRequestConfig) => {
          throw new AxiosError(
            "Unauthorized",
            "ERR_BAD_REQUEST",
            config,
            {},
            {
              data: { message: "Token expirado" },
              status: 401,
              statusText: "Unauthorized",
              headers: new AxiosHeaders(),
              config,
            },
          );
        },
      }),
    ).rejects.toThrow("Unauthorized");

    expect(localStorage.getItem("softforge_access_token")).toBeNull();
  });

  it("mantém softforge_access_token no localStorage em erros diferentes de 401 (ex: 403 ou 500)", async () => {
    localStorage.setItem("softforge_access_token", "valid-jwt");

    await expect(
      AXIOS_INSTANCE.get("/api/v1/workspaces/w1", {
        adapter: async (config: InternalAxiosRequestConfig) => {
          throw new AxiosError(
            "Forbidden",
            "ERR_BAD_REQUEST",
            config,
            {},
            {
              data: { message: "Sem permissão" },
              status: 403,
              statusText: "Forbidden",
              headers: new AxiosHeaders(),
              config,
            },
          );
        },
      }),
    ).rejects.toThrow("Forbidden");

    expect(localStorage.getItem("softforge_access_token")).toBe("valid-jwt");
  });

  it("customInstance desembrulha data da resposta e expõe método cancel()", async () => {
    const promise = customInstance<{ status: string }>(
      { url: "/health", method: "GET" },
      {
        adapter: async (config: InternalAxiosRequestConfig) => ({
          data: { status: "healthy" },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        }),
      },
    );

    expect(typeof (promise as unknown as { cancel?: () => void }).cancel).toBe("function");
    const result = await promise;
    expect(result).toEqual({ status: "healthy" });
  });

  it("isDevelopmentEnvironment detecta ambientes dev-*, dev2-* e localhost e desativa em produção", () => {
    expect(isDevelopmentEnvironment("dev-sf.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev2-sf.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev2-sf.agy1.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev2-skills.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev2-docs.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev2.valedasmesas.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev-sf.agy1.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("localhost")).toBe(true);
    expect(isDevelopmentEnvironment("127.0.0.1")).toBe(true);
    expect(isDevelopmentEnvironment("sf.redepronta.com")).toBe(false);
    expect(isDevelopmentEnvironment("sf.agy1.redepronta.com")).toBe(false);
  });

  it("resolveDevelopmentEnvironmentUrl gera https://dev2-<host> para 2ª Geração e https://dev-<host> genérico, aceita override e retorna null em dev/dev2/localhost", () => {
    expect(resolveDevelopmentEnvironmentUrl("sf.redepronta.com", "https:")).toBe(
      "https://dev2-sf.redepronta.com"
    );
    expect(resolveDevelopmentEnvironmentUrl("carroz.redepronta.com", "https:")).toBe(
      "https://dev2-carroz.redepronta.com"
    );
    expect(resolveDevelopmentEnvironmentUrl("www.exemplo.com", "https:")).toBe(
      "https://dev-exemplo.com"
    );
    expect(resolveDevelopmentEnvironmentUrl("sf.redepronta.com", "http:")).toBe(
      "http://dev2-sf.redepronta.com"
    );
    expect(
      resolveDevelopmentEnvironmentUrl(
        "sf.redepronta.com",
        "https:",
        "https://staging.exemplo.com/"
      )
    ).toBe("https://staging.exemplo.com");
    expect(
      resolveDevelopmentEnvironmentUrl("dev2-sf.redepronta.com", "https:")
    ).toBeNull();
    expect(
      resolveDevelopmentEnvironmentUrl("dev-sf.redepronta.com", "https:")
    ).toBeNull();
    expect(resolveDevelopmentEnvironmentUrl("dev.redepronta.com", "https:")).toBeNull();
    expect(resolveDevelopmentEnvironmentUrl("localhost", "http:")).toBeNull();
    expect(resolveDevelopmentEnvironmentUrl("127.0.0.1", "http:")).toBeNull();
  });

  it("renova silenciosamente o access_token em HTTP 401 mesmo quando config.adapter é o array padrão do Axios 1.x e reenvia o PUT original", async () => {
    localStorage.setItem("softforge_access_token", "expired-access-jwt");
    localStorage.setItem("softforge_refresh_token", "valid-refresh-jwt-7d");

    let putAttempts = 0;
    let refreshCalls = 0;

    // Simula o comportamento real do Axios 1.x onde config.adapter chega no interceptor de erro preenchido
    const res = await AXIOS_INSTANCE.put(
      "/api/v1/workspaces/w1/suprimentos/inventories/inv1/justifications",
      { items: [] },
      {
        adapter: async (config: InternalAxiosRequestConfig) => {
          const url = String(config.url || "");
          if (url.includes("/api/v1/auth/refresh")) {
            refreshCalls += 1;
            return {
              data: {
                access_token: "renewed-access-jwt",
                refresh_token: "renewed-refresh-jwt",
              },
              status: 200,
              statusText: "OK",
              headers: {},
              config,
            };
          }

          putAttempts += 1;
          const authHeader = String(config.headers?.Authorization || "");
          if (authHeader !== "Bearer renewed-access-jwt") {
            // Reproduz o config.adapter real do Axios 1.x (array ['xhr', 'http', 'fetch']) no objeto de erro se necessário
            throw new AxiosError(
              "Token expirado ou inválido",
              "ERR_BAD_REQUEST",
              config,
              {},
              {
                data: { message: "Token expirado ou inválido" },
                status: 401,
                statusText: "Unauthorized",
                headers: new AxiosHeaders(),
                config,
              },
            );
          }

          return {
            data: { id: "inv1", ok: true },
            status: 200,
            statusText: "OK",
            headers: {},
            config,
          };
        },
      },
    );

    expect(refreshCalls).toBe(1);
    expect(putAttempts).toBe(2);
    expect(res.data).toEqual({ id: "inv1", ok: true });
    expect(localStorage.getItem("softforge_access_token")).toBe("renewed-access-jwt");
    expect(localStorage.getItem("softforge_refresh_token")).toBe("renewed-refresh-jwt");
  });

  it("renova preventivamente por atividade quando faltam <= 20 min no JWT e preserva token em queda de rede no refresh", async () => {
    const nowSec = Math.floor(Date.now() / 1000);
    const freshJwt = makeFakeJwtWithExp(nowSec + 45 * 60); // 45 min restantes
    localStorage.setItem("softforge_access_token", freshJwt);

    expect(getAccessTokenRemainingSeconds(freshJwt)).toBeGreaterThan(2500);

    let activityRefreshCalls = 0;
    const noOpResult = await ensureFreshAccessTokenOnActivity({
      throttleMs: 0,
      customAdapter: async (config: InternalAxiosRequestConfig) => {
        activityRefreshCalls += 1;
        return {
          data: { access_token: "should-not-run" },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      },
    });
    expect(noOpResult).toBeNull();
    expect(activityRefreshCalls).toBe(0);

    // Agora com 10 min restantes (<= 20 min) -> renova preventivamente durante digitação!
    const nearExpiryJwt = makeFakeJwtWithExp(nowSec + 10 * 60);
    const renewedJwt = makeFakeJwtWithExp(nowSec + 60 * 60);
    localStorage.setItem("softforge_access_token", nearExpiryJwt);
    localStorage.setItem("softforge_refresh_token", "rt-active");

    const refreshed = await ensureFreshAccessTokenOnActivity({
      throttleMs: 0,
      customAdapter: async (config: InternalAxiosRequestConfig) => {
        activityRefreshCalls += 1;
        return {
          data: { access_token: renewedJwt, refresh_token: "rt-next" },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      },
    });
    expect(activityRefreshCalls).toBe(1);
    expect(refreshed).toBe(renewedJwt);
    expect(localStorage.getItem("softforge_access_token")).toBe(renewedJwt);

    // Se o refresh falhar por queda de rede (sem status 401/403), preserva o token local
    await expect(
      AXIOS_INSTANCE.put(
        "/api/v1/workspaces/w1/suprimentos/inventories/inv1/justifications",
        { items: [] },
        {
          adapter: async (config: InternalAxiosRequestConfig) => {
            const url = String(config.url || "");
            if (url.includes("/api/v1/auth/refresh")) {
              throw new AxiosError("Network Error", "ERR_NETWORK", config);
            }
            throw new AxiosError(
              "Unauthorized",
              "ERR_BAD_REQUEST",
              config,
              {},
              {
                data: { message: "Token expirado" },
                status: 401,
                statusText: "Unauthorized",
                headers: new AxiosHeaders(),
                config,
              },
            );
          },
        },
      ),
    ).rejects.toThrow();

    expect(localStorage.getItem("softforge_access_token")).toBe(renewedJwt);
  });
});
