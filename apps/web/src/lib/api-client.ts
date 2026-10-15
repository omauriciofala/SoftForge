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

// Interceptor de resposta: limpa token expirado em caso de 401
AXIOS_INSTANCE.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("softforge_access_token");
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
