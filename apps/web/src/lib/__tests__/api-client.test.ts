import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from "axios";
import { describe, expect, it } from "vitest";
import { AXIOS_INSTANCE, customInstance } from "../api-client";
import { isDevelopmentEnvironment } from "../utils";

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

  it("isDevelopmentEnvironment detecta ambientes dev-* e localhost e desativa em produção", () => {
    expect(isDevelopmentEnvironment("dev-softforge.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev-softforge.agy1.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("dev.redepronta.com")).toBe(true);
    expect(isDevelopmentEnvironment("localhost")).toBe(true);
    expect(isDevelopmentEnvironment("127.0.0.1")).toBe(true);
    expect(isDevelopmentEnvironment("softforge.redepronta.com")).toBe(false);
    expect(isDevelopmentEnvironment("softforge.agy1.redepronta.com")).toBe(false);
  });
});
