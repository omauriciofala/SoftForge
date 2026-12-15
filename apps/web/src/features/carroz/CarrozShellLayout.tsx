import React, { useEffect, useState } from "react";
import {
  IconBuildingStore,
  IconCar,
  IconCash,
  IconExternalLink,
  IconFileDescription,
  IconLogout,
  IconMenu2,
  IconShieldCheck,
  IconUsers,
  IconWorldDownload,
  IconX,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { updateDocumentFavicon, updateDocumentTitle, useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { carrozApi } from "./carrozApi";
import { CarrozView } from "./CarrozView";

export type CarrozPanelSection =
  | "estoque"
  | "vitrines"
  | "leads"
  | "propostas"
  | "vendas"
  | "loja"
  | "moderacao";

const VALID_SECTIONS = new Set<CarrozPanelSection>([
  "estoque",
  "vitrines",
  "leads",
  "propostas",
  "vendas",
  "loja",
  "moderacao",
]);

export const CarrozShellLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const { activeWorkspace, workspaces, setActiveWorkspace, isLoading: wsLoading } = useWorkspaces();
  const { segments, navigate } = useRouter();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const rawSection = (segments[1] || "estoque").toLowerCase() as CarrozPanelSection;
  const activeSection: CarrozPanelSection = VALID_SECTIONS.has(rawSection)
    ? rawSection === "moderacao" && !user?.is_superuser
      ? "estoque"
      : rawSection
    : "estoque";

  const { data: store } = useQuery({
    queryKey: ["carroz", "store", activeWorkspace?.id],
    queryFn: () => carrozApi.getStore(activeWorkspace!.id),
    enabled: Boolean(activeWorkspace?.id),
  });

  useEffect(() => {
    updateDocumentTitle(`${store?.name || "Painel"} — Carroz`);
    updateDocumentFavicon(IconCar, "#09090b");
  }, [store?.name]);

  const navItems: Array<{
    id: CarrozPanelSection;
    label: string;
    icon: React.ComponentType<any>;
  }> = [
    { id: "estoque", label: "Estoque", icon: IconCar },
    { id: "vitrines", label: "Vitrines Externas", icon: IconWorldDownload },
    { id: "leads", label: "Leads", icon: IconUsers },
    { id: "propostas", label: "Propostas", icon: IconFileDescription },
    { id: "vendas", label: "Vendas", icon: IconCash },
    { id: "loja", label: "Loja", icon: IconBuildingStore },
  ];

  if (user?.is_superuser) {
    navItems.push({ id: "moderacao", label: "Moderação", icon: IconShieldCheck });
  }

  const goToSection = (section: CarrozPanelSection) => {
    setMobileMenuOpen(false);
    navigate(section === "estoque" ? "/painel" : `/painel/${section}`);
  };

  if (wsLoading) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center text-sm text-muted-foreground">
        Carregando revenda...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col md:flex-row">
      {/* Sidebar Desktop + Drawer Mobile */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-60 border-r border-border bg-card flex flex-col transition-transform md:static md:translate-x-0 ${
          mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="h-14 px-4 border-b border-border flex items-center justify-between">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="inline-flex items-center gap-2 text-sm font-semibold tracking-[0.16em] uppercase"
          >
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-sm bg-neutral-950 text-white">
              <IconCar size={15} stroke={1.8} />
            </span>
            CARROZ
          </button>
          <button
            type="button"
            onClick={() => setMobileMenuOpen(false)}
            className="md:hidden text-muted-foreground hover:text-foreground"
          >
            <IconX size={18} />
          </button>
        </div>

        {workspaces.length > 1 && (
          <div className="px-3 py-2 border-b border-border">
            <select
              value={activeWorkspace?.id || ""}
              onChange={(e) => {
                const next = workspaces.find((w) => w.id === e.target.value);
                if (next) setActiveWorkspace(next);
              }}
              className="w-full h-8 rounded-md border border-input bg-background px-2 text-xs"
            >
              {workspaces.map((ws) => (
                <option key={ws.id} value={ws.id}>
                  {ws.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="flex-1 p-2 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => goToSection(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-muted hover:text-foreground"
                }`}
              >
                <Icon size={16} stroke={1.75} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t border-border space-y-2">
          {store?.slug && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="w-full justify-between text-xs h-8"
              onClick={() => navigate(`/${store.slug}`)}
            >
              <span>Vitrine</span>
              <IconExternalLink size={14} />
            </Button>
          )}
          <div className="flex items-center justify-between pt-1">
            <div className="min-w-0 pr-2">
              <p className="text-xs font-medium truncate">{user?.full_name || user?.email}</p>
              <p className="text-[11px] text-muted-foreground truncate">
                {store?.name || activeWorkspace?.name}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                void logout().then(() => navigate("/entrar", { replace: true }));
              }}
              title="Sair"
              className="p-1.5 rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <IconLogout size={16} />
            </button>
          </div>
        </div>
      </aside>

      {/* Conteúdo Principal */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-border bg-card px-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="md:hidden text-muted-foreground hover:text-foreground"
            >
              <IconMenu2 size={18} />
            </button>
            <span className="text-sm font-medium">
              {navItems.find((n) => n.id === activeSection)?.label || "Estoque"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-xs h-8"
              onClick={() => navigate("/")}
            >
              Marketplace
            </Button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 overflow-x-hidden">
          <CarrozView
            forcedSection={activeSection}
            onSectionChange={(sec) => goToSection(sec as CarrozPanelSection)}
            hideSliceSettings
          />
        </main>
      </div>
    </div>
  );
};
