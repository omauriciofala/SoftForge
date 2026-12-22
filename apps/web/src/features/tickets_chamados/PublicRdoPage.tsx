import React, { useEffect, useState } from "react";
import {
  IconAlertCircle,
  IconCheck,
  IconCopy,
  IconFileCheck,
  IconLoader2,
  IconPrinter,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { updateDocumentFavicon, updateDocumentTitle } from "@/core/router";
import { RdoReportDocument } from "./RdoReportDocument";
import { ticketsApi, TicketsRdoReportResponse } from "./ticketsApi";

export const PublicRdoPage: React.FC<{ accessCode: string }> = ({ accessCode }) => {
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [rdo, setRdo] = useState<TicketsRdoReportResponse | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    updateDocumentFavicon(IconFileCheck);
    updateDocumentTitle("Relatório Diário de Obra (RDO)");
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadPublicRdo() {
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await ticketsApi.getPublicTicketRdo(accessCode);
        if (!cancelled) {
          setRdo(res);
          updateDocumentTitle(`RDO ${res.ticket.protocol}`);
        }
      } catch (err: unknown) {
        if (!cancelled) {
          const detail =
            (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
            "RDO não encontrado para o código de acesso informado.";
          setErrorMsg(String(detail));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    void loadPublicRdo();
    return () => {
      cancelled = true;
    };
  }, [accessCode]);

  const handleCopyLink = async () => {
    if (typeof window === "undefined") return;
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground py-6 px-4 sm:px-6 print:p-0">
      <div className="mx-auto max-w-5xl space-y-4">
        <header className="rounded-lg border border-border bg-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 print:hidden">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
              <IconFileCheck size={20} />
            </div>
            <div className="min-w-0">
              <h1 className="text-sm sm:text-base font-bold text-foreground truncate">
                Relatório Diário de Obra (RDO)
              </h1>
              <p className="text-xs text-muted-foreground font-mono truncate">
                Código de Acesso: {accessCode}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void handleCopyLink()}
              className="gap-1.5"
            >
              {copied ? <IconCheck size={15} /> : <IconCopy size={15} />}
              <span>{copied ? "Copiado" : "Copiar Link"}</span>
            </Button>
            {rdo && (
              <Button
                type="button"
                size="sm"
                onClick={() => window.print()}
                className="gap-1.5"
              >
                <IconPrinter size={15} />
                <span>Imprimir / Salvar PDF</span>
              </Button>
            )}
          </div>
        </header>

        {loading && (
          <div className="rounded-lg border border-border bg-card p-10 flex flex-col items-center justify-center gap-3 text-muted-foreground">
            <IconLoader2 size={28} className="animate-spin text-primary" />
            <span className="text-xs font-medium">Carregando RDO público...</span>
          </div>
        )}

        {!loading && errorMsg && (
          <div
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive/10 p-6 flex items-start gap-3 text-destructive"
          >
            <IconAlertCircle size={20} className="shrink-0 mt-0.5" />
            <div className="space-y-1 text-xs">
              <div className="font-bold text-sm">Não foi possível abrir o RDO</div>
              <p>{errorMsg}</p>
            </div>
          </div>
        )}

        {!loading && !errorMsg && rdo && <RdoReportDocument rdo={rdo} />}
      </div>
    </div>
  );
};

export default PublicRdoPage;
