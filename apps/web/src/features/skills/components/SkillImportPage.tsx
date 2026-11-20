import React, { useRef, useState } from "react";
import { IconArrowLeft, IconFileZip, IconUpload } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  extractApiError,
  type SkillCatalogItem,
  type SkillDetailItem,
  type SkillImportResult,
} from "./skillsTypes";

export interface SkillImportPageProps {
  workspaceId: string;
  catalogs: SkillCatalogItem[];
  onImported: (skill: SkillDetailItem) => Promise<void>;
  onCancel: () => void;
}

export const SkillImportPage: React.FC<SkillImportPageProps> = ({
  workspaceId,
  catalogs,
  onImported,
  onCancel,
}) => {
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importCatalogId, setImportCatalogId] = useState("");
  const [importIsPublic, setImportIsPublic] = useState(false);
  const [importing, setImporting] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleSelectedFile = (file: File | null) => {
    setErrorMsg(null);
    setImportFile(file);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importFile) return;
    setImporting(true);
    setErrorMsg(null);
    try {
      const form = new FormData();
      form.append("file", importFile);
      if (importCatalogId) form.append("catalog_id", importCatalogId);
      form.append("is_public", String(importIsPublic));
      const res = await AXIOS_INSTANCE.post<SkillImportResult>(
        `/api/v1/workspaces/${workspaceId}/skills/import-zip`,
        form,
        { headers: { "Content-Type": "multipart/form-data" } }
      );
      await onImported(res.data.skill);
    } catch (err: unknown) {
      setErrorMsg(extractApiError(err, "Falha ao importar pacote .zip."));
    } finally {
      setImporting(false);
    }
  };

  return (
    <section className="space-y-4" data-testid="skill-import-page">
      <div>
        <button
          type="button"
          onClick={onCancel}
          data-testid="skill-import-back-btn"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
        >
          <IconArrowLeft size={14} />
          <span>Skills</span>
        </button>
      </div>

      <form id="skill-import-form" onSubmit={(e) => void handleSubmit(e)}>
        <Card className="max-w-2xl">
          <CardHeader className="border-b border-border pb-4">
            <CardTitle className="text-lg sm:text-xl font-bold tracking-tight">
              Importar Pacote .zip
            </CardTitle>
            <CardDescription className="text-xs">
              Envie um pacote .zip contendo SKILL.md e arquivos auxiliares (references/, scripts/, agents/).
            </CardDescription>
          </CardHeader>

          <CardContent className="pt-5 space-y-4">
            {errorMsg && (
              <div
                role="alert"
                className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              >
                {errorMsg}
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="skill-zip-input"
                className="text-xs font-normal text-muted-foreground"
              >
                Pacote .zip (contendo SKILL.md) *
              </label>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  const dropped = e.dataTransfer.files?.[0] || null;
                  if (dropped) handleSelectedFile(dropped);
                }}
                className={cn(
                  "rounded-lg border border-dashed p-5 text-center space-y-2 transition-colors",
                  dragOver
                    ? "border-primary bg-primary/5"
                    : "border-border bg-muted/20"
                )}
              >
                <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
                  {importFile ? <IconFileZip size={20} /> : <IconUpload size={20} />}
                </div>
                {importFile ? (
                  <div className="space-y-0.5">
                    <div className="font-mono text-xs font-semibold text-foreground">
                      {importFile.name}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {(importFile.size / 1024).toFixed(1)} KB
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    Arraste e solte o arquivo .zip aqui ou selecione pelo navegador.
                  </p>
                )}
                <div className="pt-1">
                  <input
                    ref={fileInputRef}
                    id="skill-zip-input"
                    type="file"
                    accept=".zip"
                    onChange={(e) => handleSelectedFile(e.target.files?.[0] || null)}
                    className="sr-only"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    Selecionar
                  </Button>
                </div>
              </div>
            </div>

            {catalogs.length > 0 && (
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Vincular ao catálogo (opcional)
                </label>
                <SearchableSelect
                  options={[
                    { value: "", label: "Nenhum" },
                    ...catalogs.map((c) => ({ value: c.id, label: c.name, subtitle: c.mcp_path })),
                  ]}
                  value={importCatalogId}
                  onChange={setImportCatalogId}
                  placeholder="Selecionar catálogo..."
                />
              </div>
            )}

            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2.5">
              <span className="text-xs text-muted-foreground">Publicar na vitrine aberta</span>
              <Switch checked={importIsPublic} onCheckedChange={setImportIsPublic} />
            </div>
          </CardContent>

          <div className="border-t border-border bg-muted/20 px-5 py-3 flex items-center justify-between gap-3 rounded-b-lg">
            <span className="text-xs text-muted-foreground">Máximo 5 MB (.zip)</span>
            <div className="flex items-center gap-2">
              <Button type="button" variant="outline" size="sm" onClick={onCancel}>
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={importing || !importFile}>
                {importing ? "Importando..." : "Importar"}
              </Button>
            </div>
          </div>
        </Card>
      </form>
    </section>
  );
};
