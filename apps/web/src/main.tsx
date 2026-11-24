import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./index.css";
// Fontes self-hosted (Inter + Victor Mono) usadas pelo seletor de /temas/tipografia.
// Os arquivos .woff2 são baixados sob demanda pelo navegador (font-display: swap).
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/victor-mono/400.css";
import "@fontsource/victor-mono/500.css";
import "@fontsource/victor-mono/600.css";
import "@fontsource/victor-mono/700.css";

// Recuperação transparente de rotação de hashes de chunks lazy após novos deploys (/atualizar-produção)
if (typeof window !== "undefined") {
  window.addEventListener("vite:preloadError", (event) => {
    try {
      const key = "softforge_chunk_reload_ts";
      const now = Date.now();
      const lastReload = Number(window.sessionStorage.getItem(key) || "0");
      if (now - lastReload > 15_000) {
        event.preventDefault();
        window.sessionStorage.setItem(key, String(now));
        window.location.reload();
      }
    } catch {
      // ignore storage errors
    }
  });
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
