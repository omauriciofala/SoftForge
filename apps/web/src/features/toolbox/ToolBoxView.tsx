import React, { useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { IconAlertCircle, IconBuildingBank, IconCheck } from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ListingHeader } from "@/components/ui/page-header";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ConnectionsPanel } from "./components/ConnectionsPanel";
import { type ContaAzulTab } from "./components/ContaAzulSettingsPanel";
import { ContaAzulImportWizardDialog } from "./components/ContaAzulImportWizardDialog";
import { ImportJobsPanel } from "./components/ImportJobsPanel";
import { MailImportWizardDialog } from "./components/MailImportWizardDialog";
import { toolboxKeys } from "./toolboxApi";

export { FEATURE_META } from "./meta";

export const ToolBoxView: React.FC = () => {
  const queryClient = useQueryClient();
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const { segments, navigate } = useRouter();
  const parsedRoute = useMemo(() => parseAppRouteSegments(segments), [segments]);

  const activeSection = useMemo<"importar-emails" | "conta-azul" | "conexoes">(() => {
    const seg = parsedRoute.sliceSegment?.toLowerCase() || "importar-emails";
    if (seg === "conexoes" || seg === "toolbox_conexoes" || seg === "connections") {
      return "conexoes";
    }
    if (seg === "conta-azul" || seg === "toolbox_conta_azul" || seg === "contaazul") {
      return "conta-azul";
    }
    return "importar-emails";
  }, [parsedRoute.sliceSegment]);

  const activeConnectionService = useMemo<"todas" | "email" | "conta-azul">(() => {
    if (activeSection !== "conexoes") return "todas";
    const sub = (parsedRoute.subSegment || "").toLowerCase();
    if (sub === "email" || sub === "google" || sub === "imap") {
      return "email";
    }
    if (sub === "conta-azul" || sub === "contaazul") {
      return "conta-azul";
    }
    return "todas";
  }, [activeSection, parsedRoute.subSegment]);

  const [contaAzulTab, setContaAzulTab] = useState<ContaAzulTab>(() => {
    if (typeof window !== "undefined") {
      const tab = new URLSearchParams(window.location.search).get("tab");
      if (tab === "importacoes") return "importacoes";
      if (tab === "anexos") return "anexos";
    }
    return "conexao";
  });

  const [wizardOpen, setWizardOpen] = useState(false);
  const [wizardConnId, setWizardConnId] = useState<string | null>(null);
  const [wizardInitialStep, setWizardInitialStep] = useState<1 | 2>(1);

  const [caWizardOpen, setCaWizardOpen] = useState(false);
  const [caWizardConnId, setCaWizardConnId] = useState<string | null>(null);

  const [oauthNotice, setOauthNotice] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const oauthState = params.get("oauth");

    if (activeSection === "conta-azul" && !oauthState) {
      const rawTab = params.get("tab");
      const tabParam =
        rawTab === "importacoes" || rawTab === "anexos" ? `?tab=${rawTab}` : "";
      navigate(`/tools/conexoes/conta-azul${tabParam}`);
      return;
    }

    if (!oauthState) {
      const rawTab = params.get("tab");
      if (rawTab === "importacoes") {
        setContaAzulTab("importacoes");
      } else if (rawTab === "anexos") {
        setContaAzulTab("anexos");
      }
      return;
    }

    const provider = params.get("provider") || "google";
    const connId = params.get("connection_id");
    const reason = params.get("reason");

    if (provider === "conta_azul") {
      if (oauthState === "connected" && connId) {
        setOauthNotice({
          kind: "success",
          text: "Empresa Conta Azul autorizada com sucesso! Você já pode testar a API ou iniciar uma importação.",
        });
        setContaAzulTab("conexao");
        if (wsId) {
          queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulConnections(wsId) });
        }
      } else if (oauthState === "error") {
        setOauthNotice({
          kind: "error",
          text: reason || "Não foi possível concluir a autorização com o Conta Azul.",
        });
      }
      const cleanPath = window.location.pathname;
      window.history.replaceState({}, "", cleanPath);
      if (activeSection !== "conexoes" || activeConnectionService !== "conta-azul") {
        navigate("/tools/conexoes/conta-azul");
      }
      return;
    }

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
  }, [activeSection, activeConnectionService, navigate, queryClient, wsId]);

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

  const handleOpenCaWizardForConnection = (connId?: string) => {
    setCaWizardConnId(connId || null);
    setCaWizardOpen(true);
  };

  if (!wsId) {
    return (
      <div className="p-6 text-xs text-muted-foreground">
        Selecione um workspace ativo para acessar o ToolBox.
      </div>
    );
  }

  const effectiveService =
    activeSection === "conta-azul" ? "conta-azul" : activeConnectionService;

  return (
    <div className="space-y-4">
      {activeSection === "conexoes" || activeSection === "conta-azul" ? (
        effectiveService === "email" ? (
          <ListingHeader
            title="Conexões de E-mail"
            subtitle="Contas Gmail, Workspace, IMAP e credenciais Google OAuth 2.0."
            primaryActionLabel="Conectar E-mail"
            onPrimaryAction={handleOpenNewWizard}
          />
        ) : effectiveService === "conta-azul" ? (
          <ListingHeader
            title="Conta Azul"
            subtitle="Conexão API v2, permissões e importações de Pessoas e Finanças."
          />
        ) : (
          <ListingHeader
            title="Conexões Salvas"
            subtitle="Visão geral das contas autenticadas de E-mail e Conta Azul."
            actions={
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 gap-1.5 text-xs"
                onClick={() => navigate("/tools/conexoes/conta-azul")}
              >
                <IconBuildingBank size={15} stroke={1.75} />
                <span>Conta Azul</span>
              </Button>
            }
            primaryActionLabel="Conectar E-mail"
            onPrimaryAction={handleOpenNewWizard}
          />
        )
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

      {activeSection === "conexoes" || activeSection === "conta-azul" ? (
        <ConnectionsPanel
          workspaceId={wsId}
          activeService={effectiveService}
          activeContaAzulTab={contaAzulTab}
          onContaAzulTabChange={setContaAzulTab}
          onStartImportFromConnection={handleOpenWizardForConnection}
          onStartContaAzulImportFromConnection={handleOpenCaWizardForConnection}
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

      <ContaAzulImportWizardDialog
        open={caWizardOpen}
        onClose={() => setCaWizardOpen(false)}
        workspaceId={wsId}
        initialConnectionId={caWizardConnId}
        onCreatedJob={() => {
          setContaAzulTab("importacoes");
          if (activeSection !== "conexoes" || activeConnectionService !== "conta-azul") {
            navigate("/tools/conexoes/conta-azul?tab=importacoes");
          }
        }}
      />
    </div>
  );
};
