import React, { useEffect } from "react";
import { IconCar } from "@tabler/icons-react";
import { updateDocumentFavicon, updateDocumentTitle, useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";

export const PublicCarrozPortalPage: React.FC = () => {
  const { navigate } = useRouter();
  const { user } = useAuth();

  useEffect(() => {
    updateDocumentTitle("Carroz — Veículos Seminovos");
    updateDocumentFavicon(IconCar, "#09090b");
  }, []);

  return (
    <div className="min-h-screen bg-white text-neutral-950">
      <header className="border-b border-neutral-200 px-6 h-16 flex items-center justify-between">
        <button
          type="button"
          onClick={() => navigate("/")}
          className="inline-flex items-center gap-2.5 text-sm font-semibold tracking-[0.18em] uppercase"
        >
          <span className="inline-flex h-8 w-8 items-center justify-center bg-neutral-950 text-white">
            <IconCar size={16} stroke={1.8} />
          </span>
          CARROZ
        </button>
        <div className="flex items-center gap-4 text-xs font-semibold uppercase tracking-wider">
          {user ? (
            <button type="button" onClick={() => navigate("/painel")} className="underline">
              Painel
            </button>
          ) : (
            <>
              <button type="button" onClick={() => navigate("/entrar")}>
                Entrar
              </button>
              <button
                type="button"
                onClick={() => navigate("/criar-conta")}
                className="bg-neutral-950 text-white px-4 py-2"
              >
                Anunciar
              </button>
            </>
          )}
        </div>
      </header>
      <main className="max-w-7xl mx-auto px-6 py-12">
        <h1 className="text-3xl font-semibold tracking-tight">Catálogo Carroz</h1>
      </main>
    </div>
  );
};

export default PublicCarrozPortalPage;
