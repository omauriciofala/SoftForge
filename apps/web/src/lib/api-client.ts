import axios, { type AxiosRequestConfig } from "axios";

const isProd = typeof import.meta !== "undefined" && Boolean(import.meta.env?.PROD);
const apiBase = typeof import.meta !== "undefined" ? (import.meta.env?.VITE_API_BASE_URL || "") : "";

export const AUTH_TOKEN_REFRESHED_EVENT = "softforge:auth-token-refreshed";
export const AUTH_SESSION_EXPIRED_EVENT = "softforge:auth-session-expired";

const PROACTIVE_REFRESH_THRESHOLD_SECONDS = 20 * 60; // 20 minutos antes de expirar
const ACTIVITY_CHECK_THROTTLE_MS = 30 * 1000; // no máximo 1 tentativa de rede a cada 30s
const FALLBACK_SESSION_REFRESH_INTERVAL_MS = 20 * 60 * 1000; // para sessões via cookie HttpOnly sem JWT legível

let lastSessionVerifiedAt = Date.now();
let lastActivityRefreshAttemptAt = 0;

export function markSessionActivityBaseline(timestampMs: number = Date.now()): void {
  lastSessionVerifiedAt = timestampMs;
}

export function getAccessTokenRemainingSeconds(explicitToken?: string | null): number | null {
  try {
    const raw =
      explicitToken !== undefined
        ? explicitToken
        : typeof localStorage !== "undefined"
          ? localStorage.getItem("softforge_access_token")
          : null;
    if (!raw) return null;
    const parts = raw.split(".");
    if (parts.length !== 3 || !parts[1]) return null;
    const normalized = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized + "=".repeat((4 - (normalized.length % 4)) % 4);
    const decoded = atob(padded);
    const payload = JSON.parse(decoded) as { exp?: unknown };
    if (typeof payload?.exp !== "number" || !Number.isFinite(payload.exp)) {
      return null;
    }
    return payload.exp - Math.floor(Date.now() / 1000);
  } catch {
    return null;
  }
}

export const AXIOS_INSTANCE = axios.create({
  baseURL: isProd ? apiBase : "",
  withCredentials: true, // Garante o envio e recebimento de cookies HttpOnly
});

function setRequestAuthorizationHeader(
  config: AxiosRequestConfig,
  bearerValue: string
): void {
  const headersAny = config.headers as
    | (Record<string, unknown> & { set?: (key: string, val: string) => void })
    | undefined;
  if (headersAny && typeof headersAny.set === "function") {
    headersAny.set("Authorization", bearerValue);
  } else {
    config.headers = {
      ...(config.headers || {}),
      Authorization: bearerValue,
    };
  }
}

// Interceptor para injetar token JWT do localStorage caso headers.Authorization não tenha sido fornecido
AXIOS_INSTANCE.interceptors.request.use((config) => {
  const token = localStorage.getItem("softforge_access_token");
  if (token && config.headers && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

interface RefreshOutcome {
  accessToken: string | null;
  definitiveUnauthorized: boolean;
}

let activeRefreshPromise: Promise<RefreshOutcome> | null = null;

async function executeRefreshRequest(
  customAdapter?: AxiosRequestConfig["adapter"]
): Promise<RefreshOutcome> {
  try {
    const currentRefresh = localStorage.getItem("softforge_refresh_token");
    const currentAccess = localStorage.getItem("softforge_access_token");
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (currentAccess) {
      headers.Authorization = `Bearer ${currentAccess}`;
    }
    const res = await axios.post<{
      access_token?: string;
      refresh_token?: string;
    }>(
      `${isProd ? apiBase : ""}/api/v1/auth/refresh`,
      currentRefresh ? { refresh_token: currentRefresh } : {},
      {
        withCredentials: true,
        headers,
        ...(typeof customAdapter === "function" ? { adapter: customAdapter } : {}),
      }
    );
    const nextAccess = res.data?.access_token;
    const nextRefresh = res.data?.refresh_token;
    if (nextAccess) {
      localStorage.setItem("softforge_access_token", nextAccess);
      lastSessionVerifiedAt = Date.now();
    }
    if (nextRefresh) {
      localStorage.setItem("softforge_refresh_token", nextRefresh);
    }
    if (nextAccess && typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent(AUTH_TOKEN_REFRESHED_EVENT, {
          detail: { accessToken: nextAccess },
        })
      );
    }
    return {
      accessToken: nextAccess || null,
      definitiveUnauthorized: false,
    };
  } catch (err: unknown) {
    const errStatus = (err as { response?: { status?: number } })?.response?.status;
    return {
      accessToken: null,
      definitiveUnauthorized: errStatus === 401 || errStatus === 403,
    };
  }
}

async function refreshAccessTokenInternal(
  customAdapter?: AxiosRequestConfig["adapter"]
): Promise<RefreshOutcome> {
  if (typeof customAdapter === "function") {
    return executeRefreshRequest(customAdapter);
  }
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }
  activeRefreshPromise = executeRefreshRequest().finally(() => {
    activeRefreshPromise = null;
  });
  return activeRefreshPromise;
}

export async function refreshAccessTokenSilently(
  customAdapter?: AxiosRequestConfig["adapter"]
): Promise<string | null> {
  const outcome = await refreshAccessTokenInternal(customAdapter);
  return outcome.accessToken;
}

export async function ensureFreshAccessTokenOnActivity(options?: {
  minRemainingSeconds?: number;
  throttleMs?: number;
  customAdapter?: AxiosRequestConfig["adapter"];
}): Promise<string | null> {
  const minRemaining =
    options?.minRemainingSeconds ?? PROACTIVE_REFRESH_THRESHOLD_SECONDS;
  const throttleMs = options?.throttleMs ?? ACTIVITY_CHECK_THROTTLE_MS;
  const now = Date.now();

  if (throttleMs > 0 && now - lastActivityRefreshAttemptAt < throttleMs) {
    return null;
  }

  const remaining = getAccessTokenRemainingSeconds();
  const shouldRefresh =
    remaining !== null
      ? remaining <= minRemaining
      : now - lastSessionVerifiedAt >= FALLBACK_SESSION_REFRESH_INTERVAL_MS;

  if (!shouldRefresh) {
    return null;
  }

  lastActivityRefreshAttemptAt = now;
  return refreshAccessTokenSilently(options?.customAdapter);
}

// Interceptor de resposta: renova token silenciosamente em 401 (inclusive via cookie HttpOnly) ou limpa quando irrecuperável
AXIOS_INSTANCE.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error.response?.status;
    const originalConfig = error.config as
      | (AxiosRequestConfig & { _retry?: boolean })
      | undefined;

    if (status === 401) {
      const url = String(originalConfig?.url || "");
      const isAuthEndpoint =
        url.includes("/auth/login") ||
        url.includes("/auth/refresh") ||
        url.includes("/auth/logout") ||
        url.includes("/auth/register");
      // No Axios 1.x, originalConfig.adapter padrão é ['xhr', 'http', 'fetch'] (array); apenas mocks de teste passam função
      const customAdapter =
        typeof originalConfig?.adapter === "function"
          ? originalConfig.adapter
          : undefined;
      const isTerminalBusy =
        localStorage.getItem("softforge_terminal_busy_lock") === "1";

      if (originalConfig && !originalConfig._retry && !isAuthEndpoint) {
        const tokenBeforeRefresh = localStorage.getItem("softforge_access_token");
        originalConfig._retry = true;

        const refreshOutcome = await refreshAccessTokenInternal(customAdapter);
        if (refreshOutcome.accessToken) {
          setRequestAuthorizationHeader(
            originalConfig,
            `Bearer ${refreshOutcome.accessToken}`
          );
          return AXIOS_INSTANCE(originalConfig);
        }

        // Proteção multi-aba: se outra aba renovou o token no localStorage durante o voo
        const latestStoredToken = localStorage.getItem("softforge_access_token");
        if (latestStoredToken && latestStoredToken !== tokenBeforeRefresh) {
          setRequestAuthorizationHeader(
            originalConfig,
            `Bearer ${latestStoredToken}`
          );
          return AXIOS_INSTANCE(originalConfig);
        }

        // Em falha transitória de rede/5xx no refresh, preserva tokens locais para tentar novamente ao reconectar
        if (!refreshOutcome.definitiveUnauthorized) {
          return Promise.reject(error);
        }
      }

      if (!isTerminalBusy) {
        localStorage.removeItem("softforge_access_token");
        if (!isAuthEndpoint && !url.includes("/auth/me") && typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent(AUTH_SESSION_EXPIRED_EVENT));
        }
      }
    }
    return Promise.reject(error);
  }
);

export const customInstance = <T>(
  config: AxiosRequestConfig,
  options?: AxiosRequestConfig,
): Promise<T> => {
  const source = axios.CancelToken.source();
  const promise = AXIOS_INSTANCE({
    ...config,
    ...options,
    cancelToken: source.token,
  }).then(({ data }) => data);

  // @ts-expect-error cancel token typing
  promise.cancel = () => {
    source.cancel("Query was cancelled");
  };

  return promise;
};

export default customInstance;
