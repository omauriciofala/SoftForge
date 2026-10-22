import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  IconBrain,
  IconDatabase,
  IconFileText,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSparkles,
  IconTrash,
  IconX,
} from "@tabler/icons-react";

interface KnowledgeDocument {
  id: string;
  workspace_id: string;
  title: string;
  source_type: string;
  status: string;
  chunks_count: number;
  char_count: number;
  created_at: string;
}

interface SemanticSearchResult {
  chunk_id: string;
  document_id: string;
  document_title: string;
  content: string;
  chunk_index: number;
  similarity: number;
}

export const KnowledgeView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [activeTab, setActiveTab] = useState<"documents" | "search">("documents");

  // Document list state
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchFilter, setSearchFilter] = useState("");

  // Ingestion Modal state
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newSourceType, setNewSourceType] = useState("faq");
  const [submitting, setSubmitting] = useState(false);

  // Semantic Search state
  const [searchQuery, setSearchQuery] = useState("");
  const [topK, setTopK] = useState(3);
  const [isSearching, setIsSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<SemanticSearchResult[]>([]);
  const [hasSearched, setHasSearched] = useState(false);

  const fetchDocuments = async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: KnowledgeDocument[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/knowledge/documents?page_size=50`
      );
      setDocuments(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar documentos:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, [activeWorkspace?.id]);

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newTitle.trim() || !newContent.trim()) return;

    setSubmitting(true);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/knowledge/documents`, {
        title: newTitle.trim(),
        content: newContent.trim(),
        source_type: newSourceType,
      });
      setNewTitle("");
      setNewContent("");
      setIsModalOpen(false);
      fetchDocuments();
    } catch (err) {
      console.error("Erro ao ingerir documento:", err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (docId: string) => {
    if (!activeWorkspace || !confirm("Tem certeza que deseja remover este documento e seus vetores?")) return;
    try {
      await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${activeWorkspace.id}/knowledge/documents/${docId}`);
      fetchDocuments();
    } catch (err) {
      console.error("Erro ao excluir documento:", err);
    }
  };

  const handleSemanticSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !searchQuery.trim()) return;

    setIsSearching(true);
    setHasSearched(true);
    try {
      const res = await AXIOS_INSTANCE.post<{ results: SemanticSearchResult[]; total_found: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/knowledge/search`,
        {
          query: searchQuery.trim(),
          top_k: topK,
        }
      );
      setSearchResults(res.data.results);
    } catch (err) {
      console.error("Erro na busca semântica:", err);
    } finally {
      setIsSearching(false);
    }
  };

  const totalChunks = documents.reduce((acc, doc) => acc + doc.chunks_count, 0);

  const filteredDocs = documents.filter((d) =>
    d.title.toLowerCase().includes(searchFilter.toLowerCase())
  );

  return (
    <div className="space-y-6">
      {/* Top Banner & Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <IconBrain className="h-6 w-6 text-primary" />
            Base de Conhecimento & RAG (pgvector)
          </h2>
          <p className="text-sm text-muted-foreground">
            Armazenamento vetorial com HNSW de alta dimensão (1536d) para busca semântica e suporte a agentes de IA.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {/* Tab Switcher */}
          <div className="flex bg-muted/60 p-1 rounded-lg border border-border">
            <button
              type="button"
              onClick={() => setActiveTab("documents")}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition-all ${
                activeTab === "documents"
                  ? "bg-background text-foreground shadow-sm font-semibold"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconFileText className="h-3.5 w-3.5 text-primary" />
              Documentos ({documents.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("search")}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md transition-all ${
                activeTab === "search"
                  ? "bg-background text-foreground shadow-sm font-semibold"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <IconSparkles className="h-3.5 w-3.5 text-amber-500" />
              Busca Semântica
            </button>
          </div>

          <Button
            size="sm"
            onClick={() => setIsModalOpen(true)}
            className="gap-1.5 h-9"
          >
            <IconPlus className="h-4 w-4" />
            Ingerir Documento
          </Button>
        </div>
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="border-border">
          <CardContent className="p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-primary/10 text-primary">
              <IconFileText className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground font-medium uppercase">Documentos Ativos</p>
              <p className="text-xl font-bold font-mono">{documents.length}</p>
            </div>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardContent className="p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-blue-500/10 text-blue-500">
              <IconDatabase className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground font-medium uppercase">Chunks no pgvector</p>
              <p className="text-xl font-bold font-mono">{totalChunks}</p>
            </div>
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardContent className="p-4 flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-emerald-500/10 text-emerald-500">
              <IconBrain className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground font-medium uppercase">Embeddings & Índice</p>
              <p className="text-sm font-bold font-mono text-foreground">1536 Dimensões (HNSW)</p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* TAB 1: DOCUMENTOS */}
      {activeTab === "documents" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div className="relative w-72">
              <IconSearch className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Filtrar por título..."
                value={searchFilter}
                onChange={(e) => setSearchFilter(e.target.value)}
                className="pl-9 h-9 text-xs"
              />
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={fetchDocuments}
              className="gap-1.5 h-9"
              disabled={loading}
            >
              <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Atualizar
            </Button>
          </div>

          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                    <tr>
                      <th className="py-3 px-4">Título</th>
                      <th className="py-3 px-4">Tipo</th>
                      <th className="py-3 px-4">Segmentação (Chunks)</th>
                      <th className="py-3 px-4">Tamanho</th>
                      <th className="py-3 px-4">Data de Ingestão</th>
                      <th className="py-3 px-4 text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {loading ? (
                      <tr>
                        <td colSpan={6} className="text-center py-12">
                          <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                        </td>
                      </tr>
                    ) : filteredDocs.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="text-center py-12 text-muted-foreground">
                          Nenhum documento cadastrado na base de conhecimento. Clique em "Ingerir Documento".
                        </td>
                      </tr>
                    ) : (
                      filteredDocs.map((doc) => (
                        <tr key={doc.id} className="hover:bg-muted/20 transition-colors">
                          <td className="py-3 px-4 font-semibold text-foreground">
                            {doc.title}
                          </td>
                          <td className="py-3 px-4">
                            <Badge variant="outline" className="font-mono text-[10px] uppercase">
                              {doc.source_type}
                            </Badge>
                          </td>
                          <td className="py-3 px-4">
                            <span className="font-mono text-xs font-bold text-primary">
                              {doc.chunks_count} vetores
                            </span>
                          </td>
                          <td className="py-3 px-4 text-muted-foreground font-mono">
                            {doc.char_count.toLocaleString()} caracteres
                          </td>
                          <td className="py-3 px-4 text-muted-foreground whitespace-nowrap">
                            {new Date(doc.created_at).toLocaleDateString()}
                          </td>
                          <td className="py-3 px-4 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => handleDelete(doc.id)}
                              className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                            >
                              <IconTrash className="h-3.5 w-3.5" />
                            </Button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* TAB 2: PLAYGROUND DE BUSCA SEMÂNTICA */}
      {activeTab === "search" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <IconSparkles className="h-4 w-4 text-amber-500" />
                Consulta Semântica em Linguagem Natural
              </CardTitle>
              <CardDescription className="text-xs">
                Faça perguntas conceituais. O pgvector calculará a distância de cosseno entre o vetor da pergunta e todos os chunks deste tenant.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSemanticSearch} className="space-y-4">
                <div className="flex flex-col sm:flex-row gap-3">
                  <div className="relative flex-1">
                    <IconSearch className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
                    <Input
                      placeholder="Ex: Como é feito o cancelamento de uma assinatura ou estorno?"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="pl-9 h-10 text-xs"
                      required
                    />
                  </div>
                  <div className="w-32 flex items-center gap-2">
                    <span className="text-xs text-muted-foreground">Top K:</span>
                    <Input
                      type="number"
                      min={1}
                      max={10}
                      value={topK}
                      onChange={(e) => setTopK(Number(e.target.value))}
                      className="h-10 text-xs"
                    />
                  </div>
                  <Button type="submit" disabled={isSearching} className="h-10 gap-1.5 px-6">
                    <IconSearch className="h-4 w-4" />
                    {isSearching ? "Buscando..." : "Buscar"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          {/* Resultados da Busca */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Resultados Semânticos Relevantes ({searchResults.length})
            </h3>

            {isSearching ? (
              <div className="text-center py-12">
                <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                <p className="text-xs text-muted-foreground mt-2">Calculando distâncias de cosseno no pgvector...</p>
              </div>
            ) : hasSearched && searchResults.length === 0 ? (
              <div className="text-center py-8 border border-dashed rounded-lg text-muted-foreground text-xs">
                Nenhum trecho com relevância semântica encontrado para esta consulta.
              </div>
            ) : (
              searchResults.map((res, i) => (
                <Card key={i} className="border-border hover:border-primary/50 transition-colors">
                  <CardContent className="p-4 space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-xs text-foreground flex items-center gap-1.5">
                          <IconFileText className="h-3.5 w-3.5 text-primary" />
                          {res.document_title}
                        </span>
                        <span className="text-[10px] text-muted-foreground font-mono">
                          Chunk #{res.chunk_index}
                        </span>
                      </div>
                      <Badge
                        className={`text-[10px] font-mono ${
                          res.similarity >= 0.7
                            ? "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
                            : res.similarity >= 0.4
                            ? "bg-blue-500/20 text-blue-600 dark:text-blue-400 border-blue-500/30"
                            : "bg-muted text-muted-foreground"
                        }`}
                      >
                        {(res.similarity * 100).toFixed(1)}% Similaridade
                      </Badge>
                    </div>
                    <p className="text-xs leading-relaxed text-muted-foreground whitespace-pre-wrap bg-muted/30 p-2.5 rounded border border-border/50 font-mono">
                      {res.content}
                    </p>
                  </CardContent>
                </Card>
              ))
            )}
          </div>
        </div>
      )}

      {/* MODAL DE INGESTÃO */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-card text-card-foreground border border-border rounded-xl shadow-2xl max-w-xl w-full p-6 space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <h3 className="font-bold text-base flex items-center gap-2">
                <IconBrain className="h-5 w-5 text-primary" />
                Ingerir Conteúdo na Base de Conhecimento
              </h3>
              <button
                type="button"
                onClick={() => setIsModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded hover:bg-muted"
              >
                <IconX className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleIngest} className="space-y-4 text-xs">
              <div className="space-y-1.5">
                <label className="font-semibold text-foreground">Título do Documento</label>
                <Input
                  placeholder="Ex: Política de Reembolso e Prazos"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  className="h-9 text-xs"
                  required
                />
              </div>

              <div className="space-y-1.5">
                <label className="font-semibold text-foreground">Tipo de Origem</label>
                <select
                  value={newSourceType}
                  onChange={(e) => setNewSourceType(e.target.value)}
                  className="w-full h-9 rounded-md border border-input bg-background px-3 py-1 text-xs shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                >
                  <option value="faq">FAQ / Dúvidas Frequentes</option>
                  <option value="raw_text">Manual / Texto Livre</option>
                  <option value="policy">Políticas e Termos</option>
                  <option value="product">Manual de Produto / API</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <label className="font-semibold text-foreground">Conteúdo Completo (Será segmentado em Chunks)</label>
                <textarea
                  rows={8}
                  placeholder="Cole aqui o texto completo ou perguntas e respostas..."
                  value={newContent}
                  onChange={(e) => setNewContent(e.target.value)}
                  className="w-full rounded-md border border-input bg-background p-3 text-xs shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring resize-none font-mono"
                  required
                />
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsModalOpen(false)}
                  className="h-8"
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting} className="h-8 gap-1.5">
                  <IconSparkles className="h-3.5 w-3.5" />
                  {submitting ? "Vetorizando..." : "Ingerir & Vetorizar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
