import React from "react";
import {
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconFile,
  IconFolder,
  IconLock,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DataTableCard } from "@/components/ui/data-table-card";
import type { StorageShareLinkItem } from "../types";

export interface ShareLinksSectionProps {
  isLinksContextLoading: boolean;
  shareLinks: StorageShareLinkItem[];
  copiedTokenId: string | null;
  onCopyShareUrl: (url: string, id: string) => void;
  onRevokeShareLink: (id: string) => void;
}

export const ShareLinksSection: React.FC<ShareLinksSectionProps> = ({
  isLinksContextLoading,
  shareLinks,
  copiedTokenId,
  onCopyShareUrl,
  onRevokeShareLink,
}) => {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">Links Externos de Compartilhamento</CardTitle>
        <CardDescription>
          Links públicos temporários com senha opcional e limite de downloads para arquivos ou pastas (.ZIP).
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isLinksContextLoading ? (
          <div className="py-12 flex flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
            <IconRefresh size={18} className="animate-spin text-primary" />
            <span>Carregando links compartilhados...</span>
          </div>
        ) : shareLinks.length === 0 ? (
          <div className="py-10 text-center text-sm text-muted-foreground">
            Nenhum link externo criado ainda. No Explorador, abra o menu de qualquer pasta ou arquivo e clique em{" "}
            <strong>Compartilhar Link</strong>.
          </div>
        ) : (
          <DataTableCard>
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="py-2 px-3 font-semibold">Item Compartilhado</th>
                  <th className="py-2 px-3 font-semibold">Proteção</th>
                  <th className="py-2 px-3 font-semibold">Downloads</th>
                  <th className="py-2 px-3 font-semibold">Expira em</th>
                  <th className="py-2 px-3 font-semibold text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {shareLinks.map((lk) => (
                  <tr key={lk.id} className="hover:bg-muted/40">
                    <td className="py-2.5 px-3">
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        {lk.target_type === "folder" ? (
                          <IconFolder size={15} className="text-sky-500" />
                        ) : (
                          <IconFile size={15} className="text-emerald-500" />
                        )}
                        <span>{lk.title || lk.target_name}</span>
                      </div>
                      <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                        {lk.share_url}
                      </div>
                    </td>
                    <td className="py-2.5 px-3">
                      {lk.has_password ? (
                        <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400 font-medium">
                          <IconLock size={13} /> Com Senha
                        </span>
                      ) : (
                        <span className="text-muted-foreground">Público Direto</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3">
                      {lk.download_count}
                      {lk.max_downloads ? ` / ${lk.max_downloads}` : " (ilimitado)"}
                    </td>
                    <td className="py-2.5 px-3">
                      {lk.is_expired ? (
                        <span className="text-destructive font-semibold">Expirado</span>
                      ) : lk.expires_at ? (
                        new Date(lk.expires_at).toLocaleString("pt-BR")
                      ) : (
                        "Sem expiração"
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => onCopyShareUrl(lk.share_url, lk.id)}
                        >
                          {copiedTokenId === lk.id ? (
                            <>
                              <IconCheck size={13} className="mr-1 text-emerald-500" />
                              Copiado
                            </>
                          ) : (
                            <>
                              <IconCopy size={13} className="mr-1" />
                              Copiar
                            </>
                          )}
                        </Button>
                        <a
                          href={lk.share_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border hover:bg-muted"
                          title="Testar download público"
                        >
                          <IconExternalLink size={13} />
                        </a>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 w-7 p-0 text-destructive"
                          onClick={() => onRevokeShareLink(lk.id)}
                          title="Revogar Link"
                        >
                          <IconTrash size={14} />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </DataTableCard>
        )}
      </CardContent>
    </Card>
  );
};
