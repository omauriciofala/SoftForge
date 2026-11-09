import axios, { type AxiosRequestConfig } from "axios";

const isProd = typeof import.meta !== "undefined" && Boolean(import.meta.env?.PROD);
const apiBase = typeof import.meta !== "undefined" ? (import.meta.env?.VITE_API_BASE_URL || "") : "";

export const AXIOS_INSTANCE = axios.create({
  baseURL: isProd ? apiBase : "",
  withCredentials: true, // Garante o envio e recebimento de cookies HttpOnly
});

// Interceptor para injetar token JWT do localStorage caso headers.Authorization não tenha sido fornecido
AXIOS_INSTANCE.interceptors.request.use((config) => {
  const token = localStorage.getItem("softforge_access_token");
  if (token && config.headers && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let activeRefreshPromise: Promise<string | null> | null = null;

export async function refreshAccessTokenSilently(): Promise<string | null> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }
  activeRefreshPromise = (async () => {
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
        }
      );
      const nextAccess = res.data?.access_token;
      const nextRefresh = res.data?.refresh_token;
      if (nextAccess) {
        localStorage.setItem("softforge_access_token", nextAccess);
      }
      if (nextRefresh) {
        localStorage.setItem("softforge_refresh_token", nextRefresh);
      }
      return nextAccess || null;
    } catch {
      return null;
    } finally {
      activeRefreshPromise = null;
    }
  })();
  return activeRefreshPromise;
}

// Interceptor de resposta: renova token silenciosamente quando possível ou limpa em 401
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
      const hasCustomAdapter = Boolean(originalConfig?.adapter);
      const isTerminalBusy =
        localStorage.getItem("softforge_terminal_busy_lock") === "1";
      const hasStoredRefresh = Boolean(
        localStorage.getItem("softforge_refresh_token")
      );

      if (
        originalConfig &&
        !originalConfig._retry &&
        !isAuthEndpoint &&
        !hasCustomAdapter &&
        (hasStoredRefresh || isTerminalBusy)
      ) {
        originalConfig._retry = true;
        const refreshedToken = await refreshAccessTokenSilently();
        if (refreshedToken) {
          originalConfig.headers = {
            ...(originalConfig.headers || {}),
            Authorization: `Bearer ${refreshedToken}`,
          };
          return AXIOS_INSTANCE(originalConfig);
        }
      }

      if (!isTerminalBusy) {
        localStorage.removeItem("softforge_access_token");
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
