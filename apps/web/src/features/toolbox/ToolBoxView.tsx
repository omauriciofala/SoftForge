import React, { useEffect, useMemo, useState } from "react";
import { IconAlertCircle, IconCheck } from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { ListingHeader } from "@/components/ui/page-header";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ConnectionsPanel } from "./components/ConnectionsPanel";
import { ImportJobsPanel } from "./components/ImportJobsPanel";
import { MailImportWizardDialog } from "./components/MailImportWizardDialog";

export { FEATURE_META } from "./meta";

export const ToolBoxView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const { segments, navigate } = useRouter();
  const parsedRoute = useMemo(() => parseAppRouteSegments(segments), [segments]);

  const activeSection = useMemo<"importar-emails" | "conexoes">(() => {
    const seg = parsedRoute.sliceSegment?.toLowerCase() || "importar-emails";
    if (seg === "conexoes" || seg === "toolbox_conexoes" || seg === "connections") {
      return "conexoes";
    }
    return "importar-emails";
  }, [parsedRoute.sliceSegment]);

  const [wizardOpen, setWizardOpen] = useState(false);
  const [wizardConnId, setWizardConnId] = useState<string | null>(null);
  const [wizardInitialStep, setWizardInitialStep] = useState<1 | 2>(1);
  const [oauthNotice, setOauthNotice] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const oauthState = params.get("oauth");
    if (!oauthState) return;

    const connId = params.get("connection_id");
    const reason = params.get("reason");

    if (oauthState === "connected" && connId) {
      setOauthNotice({
        kind: "success",
        text: "Conta Google autorizada com sucesso! Escolha as pastas e a caixa de destino para iniciar.",
      });
      setWizardConnId(connId);
      setWizardInitialStep(2);
      setWizardOpen(true);
    } else if (oauthState === "error") {
      setOauthNotice({
        kind: "error",
        text: reason || "Não foi possível concluir a autorização com o Google.",
      });
    }

    const cleanPath = window.location.pathname;
    window.history.replaceState({}, "", cleanPath);
    if (activeSection === "conexoes") {
      navigate("/tools/importar-emails");
    }
  }, [activeSection, navigate]);

  const handleOpenNewWizard = () => {
    setWizardConnId(null);
    setWizardInitialStep(1);
    setWizardOpen(true);
  };

  const handleOpenWizardForConnection = (connId: string) => {
    setWizardConnId(connId);
    setWizardInitialStep(2);
    setWizardOpen(true);
  };

  if (!wsId) {
    return (
      <div className="p-6 text-xs text-muted-foreground">
        Selecione um workspace ativo para acessar o ToolBox.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {activeSection === "conexoes" ? (
        <ListingHeader
          title="Conexões Salvas"
          subtitle="Contas autenticadas e credenciais Google OAuth."
          primaryActionLabel="Conectar Conta"
          onPrimaryAction={handleOpenNewWizard}
        />
      ) : (
        <ListingHeader
          title="Importar E-mails"
          subtitle="Migre caixas Gmail, Google Workspace e IMAP para o Webmail."
          primaryActionLabel="Nova Importação"
          onPrimaryAction={handleOpenNewWizard}
        />
      )}

      {oauthNotice && (
        <div
          className={`flex items-center justify-between gap-3 rounded-md border px-3 py-2 text-xs ${
            oauthNotice.kind === "success"
              ? "border-emerald-500/30 bg-emerald-500/10 text-foreground"
              : "border-destructive/30 bg-destructive/10 text-destructive"
          }`}
        >
          <div className="flex items-center gap-2">
            {oauthNotice.kind === "success" ? (
              <IconCheck size={16} className="text-emerald-600 dark:text-emerald-400" />
            ) : (
              <IconAlertCircle size={16} />
            )}
            <span>{oauthNotice.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setOauthNotice(null)}
            className="text-[11px] font-medium hover:underline"
          >
            Fechar
          </button>
        </div>
      )}

      {activeSection === "conexoes" ? (
        <ConnectionsPanel
          workspaceId={wsId}
          onStartImportFromConnection={handleOpenWizardForConnection}
        />
      ) : (
        <ImportJobsPanel workspaceId={wsId} />
      )}

      <MailImportWizardDialog
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        workspaceId={wsId}
        initialConnectionId={wizardConnId}
        initialStep={wizardInitialStep}
        onCreatedJob={() => {
          if (activeSection !== "importar-emails") {
            navigate("/tools/importar-emails");
          }
        }}
      />
    </div>
  );
};
