import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowLeft,
  IconBook2,
  IconBooks,
  IconCode,
  IconEdit,
  IconExternalLink,
  IconFileText,
  IconFolder,
  IconFolderPlus,
  IconLock,
  IconPhoto,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconTrash,
  IconWorld,
} from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, PageHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  docsApi,
  type DocsBookSummary,
  type DocsBookTree,
  type DocsBootstrap,
  type DocsChapter,
  type DocsPageDetail,
  type DocsSearchHit,
  type DocsShelfSummary,
  type DocsVisibility,
  resolveDocsPublicOrigin,
} from "./docsApi";
import { DocsPageEditorPanel } from "./components/DocsPageEditorPanel";
import { DocsStoragePickerModal } from "./components/DocsStoragePickerModal";

export { FEATURE_META } from "./meta";

type AdminSection = "estantes" | "livros" | "manual-dev" | "busca";

export const DocsAdminView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const { segments, navigate } = useRouter();

  const activeSection = useMemo<AdminSection>(() => {
    const sliceSeg = parseAppRouteSegments(segments).sliceSegment?.toLowerCase() || "estantes";
    if (sliceSeg === "livros" || sliceSeg === "docs_livros" || sliceSeg === "books") {
      return "livros";
    }
    if (sliceSeg === "manual-dev" || sliceSeg === "docs_manual_dev" || sliceSeg === "developers") {
      return "manual-dev";
    }
    if (sliceSeg === "busca" || sliceSeg === "docs_busca" || sliceSeg === "search") {
      return "busca";
    }
    return "estantes";
  }, [segments]);

  const [bootstrap, setBootstrap] = useState<DocsBootstrap | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [filterText, setFilterText] = useState("");
  const [selectedShelfFilter, setSelectedShelfFilter] = useState<string>("");

  const [activeBookTree, setActiveBookTree] = useState<DocsBookTree | null>(null);
  const [editingPage, setEditingPage] = useState<DocsPageDetail | null>(null);
  const [creatingNewPage, setCreatingNewPage] = useState(false);
  const [defaultNewPageChapterId, setDefaultNewPageChapterId] = useState<string | null>(null);

  // Modal Estante
  const [shelfModalOpen, setShelfModalOpen] = useState(false);
  const [editingShelf, setEditingShelf] = useState<DocsShelfSummary | null>(null);
  const [shelfName, setShelfName] = useState("");
  const [shelfSlug, setShelfSlug] = useState("");
  const [shelfDesc, setShelfDesc] = useState("");
  const [shelfVis, setShelfVis] = useState<DocsVisibility>("internal");
  const [shelfCoverId, setShelfCoverId] = useState<string | null>(null);
  const [shelfBookIds, setShelfBookIds] = useState<string[]>([]);
  const [savingShelf, setSavingShelf] = useState(false);

  // Modal Livro
  const [bookModalOpen, setBookModalOpen] = useState(false);
  const [editingBook, setEditingBook] = useState<DocsBookSummary | null>(null);
  const [bookName, setBookName] = useState("");
  const [bookSlug, setBookSlug] = useState("");
  const [bookDesc, setBookDesc] = useState("");
  const [bookVis, setBookVis] = useState<DocsVisibility>("internal");
  const [bookIsDevManual, setBookIsDevManual] = useState(false);
  const [bookCoverId, setBookCoverId] = useState<string | null>(null);
  const [bookShelfIds, setBookShelfIds] = useState<string[]>([]);
  const [savingBook, setSavingBook] = useState(false);

  // Modal Capítulo
  const [chapterModalOpen, setChapterModalOpen] = useState(false);
  const [editingChapter, setEditingChapter] = useState<DocsChapter | null>(null);
  const [chapterName, setChapterName] = useState("");
  const [chapterSlug, setChapterSlug] = useState("");
  const [chapterDesc, setChapterDesc] = useState("");
  const [chapterOrder, setChapterOrder] = useState(0);
  const [savingChapter, setSavingChapter] = useState(false);

  // Picker Arquivos para capas
  const [coverPickerTarget, setCoverPickerTarget] = useState<"shelf" | "book" | null>(null);

  // Busca global Admin
  const [searchQuery, setSearchQuery] = useState("");
  const [searchVis, setSearchVis] = useState<"" | DocsVisibility>("");
  const [searchHits, setSearchHits] = useState<DocsSearchHit[]>([]);
  const [searching, setSearching] = useState(false);

  const portalOrigin = useMemo(() => resolveDocsPublicOrigin(), []);

  const loadBootstrap = useCallback(async () => {
    if (!wsId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await docsApi.getBootstrap(wsId);
      setBootstrap(data);
    } catch {
      setErrorMsg("Não foi possível carregar o App Docs deste workspace.");
    } finally {
      setLoading(false);
    }
  }, [wsId]);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  const openBookTree = useCallback(
    async (bookId: string) => {
      if (!wsId) return;
      try {
        const tree = await docsApi.getBookTree(wsId, bookId);
        setActiveBookTree(tree);
        setEditingPage(null);
        setCreatingNewPage(false);
      } catch {
        setErrorMsg("Não foi possível carregar a árvore do livro.");
      }
    },
    [wsId]
  );

  const handleOpenPageEditor = async (pageId: string) => {
    if (!wsId) return;
    try {
      const detail = await docsApi.getPageDetail(wsId, pageId);
      setEditingPage(detail);
      setCreatingNewPage(false);
    } catch {
      setErrorMsg("Erro ao carregar conteúdo da página.");
    }
  };

  const openCreateShelfModal = () => {
    setEditingShelf(null);
    setShelfName("");
    setShelfSlug("");
    setShelfDesc("");
    setShelfVis("internal");
    setShelfCoverId(null);
    setShelfBookIds([]);
    setShelfModalOpen(true);
  };

  const openEditShelfModal = (shelf: DocsShelfSummary) => {
    setEditingShelf(shelf);
    setShelfName(shelf.name);
    setShelfSlug(shelf.slug);
    setShelfDesc(shelf.description || "");
    setShelfVis(shelf.visibility);
    setShelfCoverId(shelf.cover_file_id || null);
    setShelfBookIds(shelf.books.map((b) => b.id));
    setShelfModalOpen(true);
  };

  const handleSaveShelf = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wsId || !shelfName.trim()) return;
    setSavingShelf(true);
    try {
      const payload = {
        slug: shelfSlug.trim() || undefined,
        name: shelfName.trim(),
        description: shelfDesc.trim(),
        cover_file_id: shelfCoverId,
        visibility: shelfVis,
        sort_order: editingShelf?.sort_order ?? 0,
        tags: editingShelf?.tags ?? [],
        is_active: true,
        book_ids: shelfBookIds,
      };
      if (editingShelf) {
        await docsApi.updateShelf(wsId, editingShelf.id, payload);
      } else {
        await docsApi.createShelf(wsId, payload);
      }
      setShelfModalOpen(false);
      await loadBootstrap();
    } catch {
      setErrorMsg("Erro ao salvar estante.");
    } finally {
      setSavingShelf(false);
    }
  };

  const handleDeleteShelf = async (shelf: DocsShelfSummary) => {
    if (!wsId) return;
    try {
      await docsApi.deleteShelf(wsId, shelf.id);
      await loadBootstrap();
    } catch {
      setErrorMsg("Erro ao excluir estante.");
    }
  };

  const openCreateBookModal = (preselectedShelfId?: string) => {
    setEditingBook(null);
    setBookName("");
    setBookSlug("");
    setBookDesc("");
    setBookVis("internal");
    setBookIsDevManual(false);
    setBookCoverId(null);
    setBookShelfIds(preselectedShelfId ? [preselectedShelfId] : []);
    setBookModalOpen(true);
  };

  const openEditBookModal = (book: DocsBookSummary) => {
    setEditingBook(book);
    setBookName(book.name);
    setBookSlug(book.slug);
    setBookDesc(book.description || "");
    setBookVis(book.visibility);
    setBookIsDevManual(book.is_developer_manual);
    setBookCoverId(book.cover_file_id || null);
    setBookShelfIds(book.shelf_ids || []);
    setBookModalOpen(true);
  };

  const handleSaveBook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wsId || !bookName.trim()) return;
    setSavingBook(true);
    try {
      const payload = {
        slug: bookSlug.trim() || undefined,
        name: bookName.trim(),
        description: bookDesc.trim(),
        cover_file_id: bookCoverId,
        visibility: bookVis,
        is_developer_manual: bookIsDevManual,
        sort_order: editingBook?.sort_order ?? 0,
        tags: editingBook?.tags ?? [],
        is_active: true,
        shelf_ids: bookShelfIds,
      };
      if (editingBook) {
        await docsApi.updateBook(wsId, editingBook.id, payload);
      } else {
        await docsApi.createBook(wsId, payload);
      }
      setBookModalOpen(false);
      await loadBootstrap();
      if (activeBookTree && editingBook?.id === activeBookTree.id) {
        await openBookTree(activeBookTree.id);
      }
    } catch {
      setErrorMsg("Erro ao salvar livro.");
    } finally {
      setSavingBook(false);
    }
  };

  const handleDeleteBook = async (book: DocsBookSummary) => {
    if (!wsId) return;
    try {
      await docsApi.deleteBook(wsId, book.id);
      if (activeBookTree?.id === book.id) {
        setActiveBookTree(null);
      }
      await loadBootstrap();
    } catch {
      setErrorMsg("Erro ao excluir livro.");
    }
  };

  const openCreateChapterModal = () => {
    setEditingChapter(null);
    setChapterName("");
    setChapterSlug("");
    setChapterDesc("");
    setChapterOrder((activeBookTree?.chapters.length ?? 0) + 1);
    setChapterModalOpen(true);
  };

  const openEditChapterModal = (ch: DocsChapter) => {
    setEditingChapter(ch);
    setChapterName(ch.name);
    setChapterSlug(ch.slug);
    setChapterDesc(ch.description || "");
    setChapterOrder(ch.sort_order);
    setChapterModalOpen(true);
  };

  const handleSaveChapter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wsId || !activeBookTree || !chapterName.trim()) return;
    setSavingChapter(true);
    try {
      const payload = {
        slug: chapterSlug.trim() || undefined,
        name: chapterName.trim(),
        description: chapterDesc.trim(),
        sort_order: Number(chapterOrder) || 0,
        tags: editingChapter?.tags ?? [],
      };
      if (editingChapter) {
        await docsApi.updateChapter(wsId, editingChapter.id, payload);
      } else {
        await docsApi.createChapter(wsId, activeBookTree.id, payload);
      }
      setChapterModalOpen(false);
      await openBookTree(activeBookTree.id);
    } catch {
      setErrorMsg("Erro ao salvar capítulo.");
    } finally {
      setSavingChapter(false);
    }
  };

  const handleDeleteChapter = async (chapterId: string) => {
    if (!wsId || !activeBookTree) return;
    try {
      await docsApi.deleteChapter(wsId, chapterId);
      await openBookTree(activeBookTree.id);
    } catch {
      setErrorMsg("Erro ao excluir capítulo.");
    }
  };

  const handleDeletePage = async (pageId: string) => {
    if (!wsId || !activeBookTree) return;
    try {
      await docsApi.deletePage(wsId, pageId);
      await openBookTree(activeBookTree.id);
      await loadBootstrap();
    } catch {
      setErrorMsg("Erro ao excluir página.");
    }
  };

  const handleRunSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!wsId) return;
    setSearching(true);
    try {
      const res = await docsApi.searchWorkspace(
        wsId,
        searchQuery.trim(),
        searchVis || undefined
      );
      setSearchHits(res.items || []);
    } catch {
      setErrorMsg("Erro ao pesquisar na documentação.");
    } finally {
      setSearching(false);
    }
  };

  const filteredShelves = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    const list = bootstrap?.shelves || [];
    if (!q) return list;
    return list.filter(
      (s) =>
        s.name.toLowerCase().includes(q) ||
        s.slug.toLowerCase().includes(q) ||
        s.description.toLowerCase().includes(q)
    );
  }, [bootstrap?.shelves, filterText]);

  const filteredBooks = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return (bootstrap?.books || []).filter((b) => {
      if (selectedShelfFilter && !b.shelf_ids.includes(selectedShelfFilter)) {
        return false;
      }
      if (!q) return true;
      return (
        b.name.toLowerCase().includes(q) ||
        b.slug.toLowerCase().includes(q) ||
        b.description.toLowerCase().includes(q)
      );
    });
  }, [bootstrap?.books, filterText, selectedShelfFilter]);

  const devManualBook = useMemo(
    () =>
      (bootstrap?.books || []).find(
        (b) => b.is_developer_manual || b.slug === "manual-do-desenvolvedor"
      ) || null,
    [bootstrap?.books]
  );

  // Modo Editor de Página Markdown em Split-View
  if (activeBookTree && (editingPage || creatingNewPage)) {
    return (
      <div className="space-y-4">
        <DocsPageEditorPanel
          workspaceId={wsId}
          bookId={activeBookTree.id}
          bookName={activeBookTree.name}
          bookVisibility={activeBookTree.visibility}
          chapters={activeBookTree.chapters}
          initialPage={editingPage}
          defaultChapterId={defaultNewPageChapterId}
          onCancel={() => {
            setEditingPage(null);
            setCreatingNewPage(false);
          }}
          onSaved={(saved) => {
            setEditingPage(saved);
            setCreatingNewPage(false);
            void openBookTree(activeBookTree.id);
            void loadBootstrap();
          }}
        />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Docs"
        subtitle="Estantes, livros, páginas Markdown e Manual Dev."
        sliceId="docs"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={portalOrigin}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground hover:bg-muted"
            >
              <IconExternalLink size={14} />
              <span>Abrir Portal Docs</span>
            </a>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadBootstrap()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconRefresh size={14} />
              <span>Atualizar</span>
            </Button>
            {activeSection === "estantes" && !activeBookTree && (
              <Button type="button" size="sm" onClick={openCreateShelfModal} className="h-8 gap-1.5 text-xs">
                <IconPlus size={14} />
                <span>Nova Estante</span>
              </Button>
            )}
            {(activeSection === "livros" || activeSection === "estantes") && !activeBookTree && (
              <Button
                type="button"
                variant={activeSection === "livros" ? "default" : "outline"}
                size="sm"
                onClick={() => openCreateBookModal()}
                className="h-8 gap-1.5 text-xs"
              >
                <IconPlus size={14} />
                <span>Novo Livro</span>
              </Button>
            )}
          </div>
        }
      />

      {errorMsg && (
        <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      {/* Métricas compactas + Navegação entre visões do App Docs */}
      {!activeBookTree && (
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-border pb-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["estantes", "Estantes", IconBooks, "/doc/estantes"],
                ["livros", "Livros", IconBook2, "/doc/livros"],
                ["manual-dev", "Manual Dev", IconCode, "/doc/manual-dev"],
                ["busca", "Busca", IconSearch, "/doc/busca"],
              ] as const
            ).map(([key, label, IconComp, path]) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setActiveBookTree(null);
                  navigate(path);
                }}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeSection === key
                    ? "bg-primary text-primary-foreground"
                    : "border border-border bg-card text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconComp size={14} />
                <span>{label}</span>
              </button>
            ))}
          </div>

          {bootstrap && (
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <span>{bootstrap.stats.total_shelves} estantes</span>
              <span>·</span>
              <span>{bootstrap.stats.total_books} livros</span>
              <span>·</span>
              <span>{bootstrap.stats.total_pages} páginas</span>
              <span>·</span>
              <span>{bootstrap.stats.public_pages} públicas</span>
              <span>·</span>
              <span>{bootstrap.stats.internal_pages} internas</span>
            </div>
          )}
        </div>
      )}

      {/* Árvore detalhada de um Livro aberto */}
      {activeBookTree ? (
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
            <div className="space-y-1">
              <button
                type="button"
                onClick={() => setActiveBookTree(null)}
                className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
              >
                <IconArrowLeft size={13} />
                <span>Voltar para lista</span>
              </button>
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="text-xl font-bold text-foreground">{activeBookTree.name}</h2>
                <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                  {activeBookTree.visibility === "public" ? <IconWorld size={14} className="text-primary" /> : <IconLock size={14} />}
                  <span>{activeBookTree.visibility === "public" ? "Público" : "Interno"}</span>
                </span>
                {activeBookTree.is_developer_manual && (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
                    <IconCode size={14} />
                    <span>/developers</span>
                  </span>
                )}
              </div>
              {activeBookTree.description && (
                <p className="text-xs text-muted-foreground">{activeBookTree.description}</p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => openEditBookModal(activeBookTree)}
                className="h-8 gap-1.5 text-xs"
              >
                <IconEdit size={14} />
                <span>Configurar Livro</span>
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={openCreateChapterModal}
                className="h-8 gap-1.5 text-xs"
              >
                <IconFolderPlus size={14} />
                <span>Novo Capítulo</span>
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  setEditingPage(null);
                  setDefaultNewPageChapterId(null);
                  setCreatingNewPage(true);
                }}
                className="h-8 gap-1.5 text-xs"
              >
                <IconPlus size={14} />
                <span>Nova Página</span>
              </Button>
            </div>
          </div>

          {/* Páginas Soltas do Livro */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                Páginas Diretas ({activeBookTree.loose_pages.length})
              </h3>
            </div>
            {activeBookTree.loose_pages.length === 0 ? (
              <p className="text-xs text-muted-foreground py-2">Nenhuma página sem capítulo neste livro.</p>
            ) : (
              <div className="divide-y divide-border/70">
                {activeBookTree.loose_pages.map((pg) => (
                  <div key={pg.id} className="py-2.5 flex items-center justify-between gap-3">
                    <button
                      type="button"
                      onClick={() => void handleOpenPageEditor(pg.id)}
                      className="flex items-center gap-2.5 text-left min-w-0 flex-1 hover:text-primary"
                    >
                      <IconFileText size={16} className="text-muted-foreground shrink-0" />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-foreground truncate">{pg.title}</div>
                        <div className="text-[11px] text-muted-foreground truncate">
                          /{pg.slug} · {pg.visibility === "public" ? "Pública" : "Interna"} · {pg.status === "published" ? "Publicada" : "Rascunho"} · v{pg.current_revision_number}
                        </div>
                      </div>
                    </button>
                    <ActionMenu align="right">
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar Markdown"
                        onClick={() => void handleOpenPageEditor(pg.id)}
                      />
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir Página"
                        variant="danger"
                        onClick={() => void handleDeletePage(pg.id)}
                      />
                    </ActionMenu>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Capítulos e Suas Páginas */}
          {activeBookTree.chapters.map((ch) => (
            <div key={ch.id} className="rounded-xl border border-border bg-card p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-3 border-b border-border/60 pb-2.5">
                <div className="flex items-center gap-2 min-w-0">
                  <IconFolder size={17} className="text-primary shrink-0" />
                  <div className="min-w-0">
                    <h3 className="text-sm font-bold text-foreground truncate">{ch.name}</h3>
                    {ch.description && <p className="text-[11px] text-muted-foreground truncate">{ch.description}</p>}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setEditingPage(null);
                      setDefaultNewPageChapterId(ch.id);
                      setCreatingNewPage(true);
                    }}
                    className="h-7 px-2.5 text-[11px] gap-1"
                  >
                    <IconPlus size={13} />
                    <span>Página</span>
                  </Button>
                  <ActionMenu align="right">
                    <ActionMenuItem
                      icon={<IconEdit size={14} />}
                      label="Editar Capítulo"
                      onClick={() => openEditChapterModal(ch)}
                    />
                    <ActionMenuDivider />
                    <ActionMenuItem
                      icon={<IconTrash size={14} />}
                      label="Excluir Capítulo"
                      variant="danger"
                      onClick={() => void handleDeleteChapter(ch.id)}
                    />
                  </ActionMenu>
                </div>
              </div>

              {ch.pages.length === 0 ? (
                <p className="text-xs text-muted-foreground py-1">Capítulo vazio.</p>
              ) : (
                <div className="divide-y divide-border/60">
                  {ch.pages.map((pg) => (
                    <div key={pg.id} className="py-2 flex items-center justify-between gap-3">
                      <button
                        type="button"
                        onClick={() => void handleOpenPageEditor(pg.id)}
                        className="flex items-center gap-2.5 text-left min-w-0 flex-1 hover:text-primary"
                      >
                        <IconFileText size={15} className="text-muted-foreground shrink-0" />
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-foreground truncate">{pg.title}</div>
                          <div className="text-[11px] text-muted-foreground truncate">
                            /{pg.slug} · {pg.visibility === "public" ? "Pública" : "Interna"} · {pg.status === "published" ? "Publicada" : "Rascunho"} · v{pg.current_revision_number}
                          </div>
                        </div>
                      </button>
                      <ActionMenu align="right">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          label="Editar Markdown"
                          onClick={() => void handleOpenPageEditor(pg.id)}
                        />
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          label="Excluir Página"
                          variant="danger"
                          onClick={() => void handleDeletePage(pg.id)}
                        />
                      </ActionMenu>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      ) : activeSection === "estantes" ? (
        <div className="space-y-4">
          <ListingFilters
            tableKey="docs-shelves"
            searchValue={filterText}
            onSearchChange={setFilterText}
            searchPlaceholder="Filtrar estantes por nome ou slug..."
          />

          {loading ? (
            <div className="py-12 text-center text-xs text-muted-foreground">Carregando estantes...</div>
          ) : filteredShelves.length === 0 ? (
            <DataTableCard>
              <EmptyState
                title="Nenhuma estante encontrada"
                description="Crie a primeira estante temática ou execute a migração BookStack/VitePress."
                actionLabel="Nova Estante"
                onAction={openCreateShelfModal}
              />
            </DataTableCard>
          ) : (
            <DataTableCard tableKey="docs-shelves">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">Estante</th>
                    <th className="px-4 py-2.5 font-semibold">Slug</th>
                    <th className="px-4 py-2.5 font-semibold">Visibilidade</th>
                    <th className="px-4 py-2.5 font-semibold">Livros</th>
                    <th className="px-4 py-2.5 font-semibold text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredShelves.map((sh) => (
                    <tr key={sh.id} className="hover:bg-muted/20">
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          {sh.cover_url ? (
                            <img src={sh.cover_url} alt={sh.name} className="h-9 w-9 rounded object-cover border border-border" />
                          ) : (
                            <div className="h-9 w-9 rounded border border-border bg-muted/40 flex items-center justify-center text-muted-foreground">
                              <IconBooks size={16} />
                            </div>
                          )}
                          <div>
                            <div className="font-semibold text-foreground">{sh.name}</div>
                            {sh.description && (
                              <div className="text-[11px] text-muted-foreground line-clamp-1 max-w-md">{sh.description}</div>
                            )}
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-muted-foreground">{sh.slug}</td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1 text-foreground">
                          {sh.visibility === "public" ? <IconWorld size={14} className="text-primary" /> : <IconLock size={14} />}
                          <span>{sh.visibility === "public" ? "Pública" : "Interna"}</span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">{sh.books_count} livro(s)</td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right">
                          <ActionMenuItem
                            icon={<IconBook2 size={14} />}
                            label="Filtrar Livros"
                            onClick={() => {
                              setSelectedShelfFilter(sh.id);
                              navigate("/doc/livros");
                            }}
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar Estante"
                            onClick={() => openEditShelfModal(sh)}
                          />
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir Estante"
                            variant="danger"
                            onClick={() => void handleDeleteShelf(sh)}
                          />
                        </ActionMenu>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTableCard>
          )}
        </div>
      ) : activeSection === "livros" ? (
        <div className="space-y-4">
          <ListingFilters
            tableKey="docs-books"
            searchValue={filterText}
            onSearchChange={setFilterText}
            searchPlaceholder="Filtrar livros por nome ou slug..."
            rightSlot={
              <select
                value={selectedShelfFilter}
                onChange={(e) => setSelectedShelfFilter(e.target.value)}
                className="h-8 rounded-md border border-input bg-background px-2.5 text-xs"
              >
                <option value="">Todas as estantes</option>
                {(bootstrap?.shelves || []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            }
          />

          {filteredBooks.length === 0 ? (
            <DataTableCard>
              <EmptyState
                title="Nenhum livro encontrado"
                description="Crie um novo livro ou ajuste o filtro selecionado."
                actionLabel="Novo Livro"
                onAction={() => openCreateBookModal()}
              />
            </DataTableCard>
          ) : (
            <DataTableCard tableKey="docs-books">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">Livro</th>
                    <th className="px-4 py-2.5 font-semibold">Estantes</th>
                    <th className="px-4 py-2.5 font-semibold">Visibilidade</th>
                    <th className="px-4 py-2.5 font-semibold">Estrutura</th>
                    <th className="px-4 py-2.5 font-semibold text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredBooks.map((bk) => (
                    <tr key={bk.id} className="hover:bg-muted/20">
                      <td className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => void openBookTree(bk.id)}
                          className="flex items-center gap-3 text-left group"
                        >
                          {bk.cover_url ? (
                            <img src={bk.cover_url} alt={bk.name} className="h-9 w-9 rounded object-cover border border-border" />
                          ) : (
                            <div className="h-9 w-9 rounded border border-border bg-muted/40 flex items-center justify-center text-muted-foreground">
                              <IconBook2 size={16} />
                            </div>
                          )}
                          <div>
                            <div className="font-semibold text-foreground group-hover:text-primary">{bk.name}</div>
                            <div className="text-[11px] font-mono text-muted-foreground">
                              /{bk.slug} {bk.is_developer_manual ? "· /developers" : ""}
                            </div>
                          </div>
                        </button>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {bk.shelf_slugs.length > 0 ? bk.shelf_slugs.join(", ") : "Sem estante"}
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1 text-foreground">
                          {bk.visibility === "public" ? <IconWorld size={14} className="text-primary" /> : <IconLock size={14} />}
                          <span>{bk.visibility === "public" ? "Público" : "Interno"}</span>
                        </span>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {bk.chapters_count} cap. · {bk.pages_count} pág.
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right">
                          <ActionMenuItem
                            icon={<IconFolder size={14} />}
                            label="Abrir Capítulos e Páginas"
                            onClick={() => void openBookTree(bk.id)}
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar Livro"
                            onClick={() => openEditBookModal(bk)}
                          />
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir Livro"
                            variant="danger"
                            onClick={() => void handleDeleteBook(bk)}
                          />
                        </ActionMenu>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTableCard>
          )}
        </div>
      ) : activeSection === "manual-dev" ? (
        <div className="space-y-4">
          <div className="rounded-xl border border-border bg-card p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
              <div>
                <h2 className="text-base font-bold text-foreground">
                  Livro Vinculado ao Manual do Desenvolvedor (/developers)
                </h2>
                <p className="text-xs text-muted-foreground">
                  As páginas públicas publicadas deste livro alimentam automaticamente /developers, /llms.txt e /llms-full.txt.
                </p>
              </div>
              {devManualBook && (
                <Button
                  type="button"
                  size="sm"
                  onClick={() => void openBookTree(devManualBook.id)}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconEdit size={14} />
                  <span>Gerenciar Capítulos e Páginas</span>
                </Button>
              )}
            </div>

            {devManualBook ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="rounded-lg border border-border bg-background p-4 space-y-1.5">
                  <div className="font-bold text-foreground">{devManualBook.name}</div>
                  <div className="font-mono text-muted-foreground">slug: {devManualBook.slug}</div>
                  <div className="text-muted-foreground">
                    {devManualBook.chapters_count} capítulo(s) · {devManualBook.pages_count} página(s)
                  </div>
                </div>
                <div className="rounded-lg border border-border bg-background p-4 space-y-1.5">
                  <div className="font-bold text-foreground">Endpoints Públicos Ativos</div>
                  <div className="flex flex-wrap gap-3 pt-1 font-mono">
                    <a href={`${portalOrigin}/developers`} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                      /developers
                    </a>
                    <a href={`${portalOrigin}/developers/referencia`} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                      Scalar API
                    </a>
                    <a href="/developers/openapi.json" target="_blank" rel="noreferrer" className="text-primary hover:underline">
                      openapi.json
                    </a>
                    <a href="/developers/openapi.yaml" target="_blank" rel="noreferrer" className="text-primary hover:underline">
                      openapi.yaml
                    </a>
                    <a href="/llms.txt" target="_blank" rel="noreferrer" className="text-primary hover:underline">
                      /llms.txt
                    </a>
                  </div>
                </div>
              </div>
            ) : (
              <EmptyState
                title="Nenhum livro marcado como Manual do Desenvolvedor"
                description="Crie ou edite um livro público e ative a opção 'Usar em /developers'."
                actionLabel="Criar Livro"
                onAction={() => openCreateBookModal()}
              />
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <form onSubmit={(e) => void handleRunSearch(e)} className="flex flex-wrap items-center gap-2.5">
            <ClearableInput
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onClear={() => {
                setSearchQuery("");
                setSearchHits([]);
              }}
              placeholder="Pesquisar título, conteúdo Markdown ou slug..."
              className="max-w-md flex-1"
            />
            <select
              value={searchVis}
              onChange={(e) => setSearchVis(e.target.value as "" | DocsVisibility)}
              className="h-9 rounded-md border border-input bg-background px-3 text-xs"
            >
              <option value="">Todas as visibilidades</option>
              <option value="public">Somente Públicas</option>
              <option value="internal">Somente Internas</option>
            </select>
            <Button type="submit" size="sm" disabled={searching} className="h-9 gap-1.5 text-xs">
              <IconSearch size={14} />
              <span>{searching ? "Buscando..." : "Pesquisar"}</span>
            </Button>
          </form>

          {searchHits.length === 0 ? (
            <DataTableCard>
              <EmptyState
                title="Sem resultados carregados"
                description="Digite um termo acima e pressione Pesquisar."
                icon={<IconSearch size={22} />}
              />
            </DataTableCard>
          ) : (
            <DataTableCard tableKey="docs-search">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">Título</th>
                    <th className="px-4 py-2.5 font-semibold">Tipo</th>
                    <th className="px-4 py-2.5 font-semibold">Visibilidade</th>
                    <th className="px-4 py-2.5 font-semibold text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {searchHits.map((hit) => (
                    <tr key={`${hit.entity_type}-${hit.id}`} className="hover:bg-muted/20">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground">{hit.title}</div>
                        {hit.snippet && <div className="text-[11px] text-muted-foreground line-clamp-1">{hit.snippet}</div>}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {hit.entity_type === "shelf" ? "Estante" : hit.entity_type === "book" ? "Livro" : "Página"}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {hit.visibility === "public" ? "Pública" : "Interna"}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            if (hit.entity_type === "book") {
                              void openBookTree(hit.id);
                            } else if (hit.entity_type === "page") {
                              const parentBook = (bootstrap?.books || []).find((b) => b.slug === hit.book_slug);
                              if (parentBook) {
                                void openBookTree(parentBook.id).then(() => handleOpenPageEditor(hit.id));
                              }
                            }
                          }}
                          className="h-7 px-2.5 text-[11px]"
                        >
                          Abrir
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTableCard>
          )}
        </div>
      )}

      {/* Modal Criar/Editar Estante */}
      <Modal
        open={shelfModalOpen}
        onClose={() => setShelfModalOpen(false)}
        title={editingShelf ? "Editar Estante" : "Nova Estante"}
        icon={<IconBooks size={18} className="text-primary" />}
        size="lg"
      >
        <form onSubmit={(e) => void handleSaveShelf(e)} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Nome da Estante</label>
              <input
                type="text"
                required
                value={shelfName}
                onChange={(e) => setShelfName(e.target.value)}
                className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Slug</label>
              <input
                type="text"
                value={shelfSlug}
                onChange={(e) => setShelfSlug(e.target.value)}
                placeholder="opcional"
                className="w-full h-9 rounded-md border border-input bg-background px-3 font-mono text-xs"
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Descrição</label>
            <textarea
              rows={2}
              value={shelfDesc}
              onChange={(e) => setShelfDesc(e.target.value)}
              className="w-full rounded-md border border-input bg-background p-2.5 text-xs"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <Switch
              checked={shelfVis === "public"}
              onCheckedChange={(checked) => setShelfVis(checked ? "public" : "internal")}
              label="Estante Pública (visível sem login em docs.redepronta.com)"
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCoverPickerTarget("shelf")}
              className="h-8 gap-1.5 text-xs"
            >
              <IconPhoto size={14} />
              <span>{shelfCoverId ? "Capa Selecionada" : "Escolher Capa (Arquivos)"}</span>
            </Button>
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Livros vinculados (M:N)</label>
            <div className="max-h-40 overflow-y-auto rounded-md border border-border bg-background p-2.5 space-y-1.5">
              {(bootstrap?.books || []).map((bk) => {
                const checked = shelfBookIds.includes(bk.id);
                return (
                  <label key={bk.id} className="flex items-center gap-2 text-xs cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => {
                        setShelfBookIds((prev) =>
                          e.target.checked ? [...prev, bk.id] : prev.filter((id) => id !== bk.id)
                        );
                      }}
                    />
                    <span className="font-medium text-foreground">{bk.name}</span>
                    <span className="text-muted-foreground font-mono">/{bk.slug}</span>
                  </label>
                );
              })}
              {(bootstrap?.books || []).length === 0 && (
                <p className="text-xs text-muted-foreground">Nenhum livro criado ainda.</p>
              )}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setShelfModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={savingShelf}>
              {savingShelf ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Modal Criar/Editar Livro */}
      <Modal
        open={bookModalOpen}
        onClose={() => setBookModalOpen(false)}
        title={editingBook ? "Editar Livro" : "Novo Livro"}
        icon={<IconBook2 size={18} className="text-primary" />}
        size="lg"
      >
        <form onSubmit={(e) => void handleSaveBook(e)} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Nome do Livro</label>
              <input
                type="text"
                required
                value={bookName}
                onChange={(e) => setBookName(e.target.value)}
                className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Slug</label>
              <input
                type="text"
                value={bookSlug}
                onChange={(e) => setBookSlug(e.target.value)}
                placeholder="opcional"
                className="w-full h-9 rounded-md border border-input bg-background px-3 font-mono text-xs"
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Descrição</label>
            <textarea
              rows={2}
              value={bookDesc}
              onChange={(e) => setBookDesc(e.target.value)}
              className="w-full rounded-md border border-input bg-background p-2.5 text-xs"
            />
          </div>

          <div className="space-y-2.5">
            <Switch
              checked={bookVis === "public"}
              onCheckedChange={(checked) => setBookVis(checked ? "public" : "internal")}
              label="Livro Público (exposto sem login em docs.redepronta.com)"
            />
            <Switch
              checked={bookIsDevManual}
              onCheckedChange={(checked) => setBookIsDevManual(checked)}
              label="Usar este livro em /developers (Manual do Desenvolvedor)"
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCoverPickerTarget("book")}
              className="h-8 gap-1.5 text-xs"
            >
              <IconPhoto size={14} />
              <span>{bookCoverId ? "Capa Selecionada" : "Escolher Capa (Arquivos)"}</span>
            </Button>
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Estantes associadas</label>
            <div className="max-h-36 overflow-y-auto rounded-md border border-border bg-background p-2.5 space-y-1.5">
              {(bootstrap?.shelves || []).map((sh) => {
                const checked = bookShelfIds.includes(sh.id);
                return (
                  <label key={sh.id} className="flex items-center gap-2 text-xs cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => {
                        setBookShelfIds((prev) =>
                          e.target.checked ? [...prev, sh.id] : prev.filter((id) => id !== sh.id)
                        );
                      }}
                    />
                    <span className="font-medium text-foreground">{sh.name}</span>
                  </label>
                );
              })}
              {(bootstrap?.shelves || []).length === 0 && (
                <p className="text-xs text-muted-foreground">Nenhuma estante criada ainda.</p>
              )}
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setBookModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={savingBook}>
              {savingBook ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Modal Criar/Editar Capítulo */}
      <Modal
        open={chapterModalOpen}
        onClose={() => setChapterModalOpen(false)}
        title={editingChapter ? "Editar Capítulo" : "Novo Capítulo"}
        icon={<IconFolder size={18} className="text-primary" />}
        size="md"
      >
        <form onSubmit={(e) => void handleSaveChapter(e)} className="space-y-4">
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Nome do Capítulo</label>
            <input
              type="text"
              required
              value={chapterName}
              onChange={(e) => setChapterName(e.target.value)}
              className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Slug</label>
              <input
                type="text"
                value={chapterSlug}
                onChange={(e) => setChapterSlug(e.target.value)}
                placeholder="opcional"
                className="w-full h-9 rounded-md border border-input bg-background px-3 font-mono text-xs"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Ordem</label>
              <input
                type="number"
                value={chapterOrder}
                onChange={(e) => setChapterOrder(Number(e.target.value))}
                className="w-full h-9 rounded-md border border-input bg-background px-3 text-xs"
              />
            </div>
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Descrição</label>
            <textarea
              rows={2}
              value={chapterDesc}
              onChange={(e) => setChapterDesc(e.target.value)}
              className="w-full rounded-md border border-input bg-background p-2.5 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setChapterModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" size="sm" disabled={savingChapter}>
              {savingChapter ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      </Modal>

      <DocsStoragePickerModal
        open={coverPickerTarget !== null}
        workspaceId={wsId}
        imagesOnly
        defaultPublic={coverPickerTarget === "shelf" ? shelfVis === "public" : bookVis === "public"}
        title="Escolher Imagem de Capa no Hub Arquivos"
        onClose={() => setCoverPickerTarget(null)}
        onSelect={(file) => {
          if (coverPickerTarget === "shelf") {
            setShelfCoverId(file.id);
          } else if (coverPickerTarget === "book") {
            setBookCoverId(file.id);
          }
          setCoverPickerTarget(null);
        }}
      />
    </div>
  );
};
