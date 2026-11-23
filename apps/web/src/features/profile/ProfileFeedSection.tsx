import React, { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconActivity,
  IconAlertTriangle,
  IconEdit,
  IconFile,
  IconHeart,
  IconHeartFilled,
  IconLock,
  IconMessageCircle,
  IconNews,
  IconPaperclip,
  IconPhoto,
  IconSend,
  IconTrash,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  createFeedComment,
  createFeedPost,
  deleteFeedComment,
  deleteFeedPost,
  listProfileFeed,
  profileKeys,
  toggleFeedPostLike,
  updateFeedPost,
  uploadFeedAttachment,
  withProfileAuthMediaUrl,
  type ProfileFeedAttachment,
  type ProfileFeedEntry,
  type ProfileFeedPost,
  type ProfileFeedSource,
} from "./profileApi";

const SOURCE_FILTERS: Array<{ value: ProfileFeedSource; label: string }> = [
  { value: "all", label: "Todos" },
  { value: "posts", label: "Publicações" },
  { value: "activity", label: "Atividades do sistema" },
];

function getInitials(name?: string | null): string {
  const cleaned = (name || "").trim();
  if (!cleaned) return "SF";
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0] || ""}${parts[parts.length - 1][0] || ""}`.toUpperCase();
}

function formatDateTimePtBr(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function isImageMime(mime?: string | null): boolean {
  const m = (mime || "").toLowerCase();
  return m.startsWith("image/") && !m.includes("svg");
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const ProfileFeedSection: React.FC = () => {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspaces();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const workspaceId = activeWorkspace?.id || "";

  const [source, setSource] = useState<ProfileFeedSource>("all");
  const [content, setContent] = useState("");
  const [visibility, setVisibility] = useState<"workspace" | "private">("workspace");
  const [pendingAttachments, setPendingAttachments] = useState<ProfileFeedAttachment[]>([]);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [isUploadingFile, setIsUploadingFile] = useState(false);

  const [editingPostId, setEditingPostId] = useState<string | null>(null);
  const [editingContent, setEditingContent] = useState("");
  const [editingVisibility, setEditingVisibility] = useState<"workspace" | "private">("workspace");

  const [commentDrafts, setCommentDrafts] = useState<Record<string, string>>({});

  const feedQuery = useQuery({
    queryKey: profileKeys.feed(workspaceId, source),
    queryFn: () => listProfileFeed(workspaceId, { source }),
    enabled: Boolean(workspaceId),
  });

  const invalidateFeed = () => {
    queryClient.invalidateQueries({ queryKey: [...profileKeys.all, "feed", workspaceId] });
  };

  const createPostMutation = useMutation({
    mutationFn: () =>
      createFeedPost(workspaceId, {
        content: content.trim(),
        visibility,
        attachment_file_ids: pendingAttachments.map((a) => a.storage_file_id),
      }),
    onSuccess: () => {
      setContent("");
      setVisibility("workspace");
      setPendingAttachments([]);
      setFeedError(null);
      invalidateFeed();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        "Não foi possível publicar no Meu Feed.";
      setFeedError(msg);
    },
  });

  const updatePostMutation = useMutation({
    mutationFn: ({
      postId,
      nextContent,
      nextVisibility,
    }: {
      postId: string;
      nextContent: string;
      nextVisibility: "workspace" | "private";
    }) =>
      updateFeedPost(workspaceId, postId, {
        content: nextContent,
        visibility: nextVisibility,
      }),
    onSuccess: () => {
      setEditingPostId(null);
      setEditingContent("");
      setFeedError(null);
      invalidateFeed();
    },
    onError: (err: unknown) => {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        "Não foi possível atualizar a publicação.";
      setFeedError(msg);
    },
  });

  const deletePostMutation = useMutation({
    mutationFn: (postId: string) => deleteFeedPost(workspaceId, postId),
    onSuccess: () => {
      invalidateFeed();
    },
  });

  const likePostMutation = useMutation({
    mutationFn: (postId: string) => toggleFeedPostLike(workspaceId, postId),
    onSuccess: () => {
      invalidateFeed();
    },
  });

  const createCommentMutation = useMutation({
    mutationFn: ({ postId, text }: { postId: string; text: string }) =>
      createFeedComment(workspaceId, postId, text),
    onSuccess: (_data, variables) => {
      setCommentDrafts((prev) => ({ ...prev, [variables.postId]: "" }));
      invalidateFeed();
    },
  });

  const deleteCommentMutation = useMutation({
    mutationFn: ({ postId, commentId }: { postId: string; commentId: string }) =>
      deleteFeedComment(workspaceId, postId, commentId),
    onSuccess: () => {
      invalidateFeed();
    },
  });

  const handleAttachmentSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (!files.length || !workspaceId) return;
    setFeedError(null);

    for (const file of files) {
      const lowerName = file.name.toLowerCase();
      const lowerMime = (file.type || "").toLowerCase();
      if (lowerName.endsWith(".svg") || lowerMime === "image/svg+xml") {
        setFeedError("Arquivos SVG não são permitidos por segurança no Meu Feed. Envie PNG, JPG, WEBP, PDF ou TXT.");
        continue;
      }
      if (pendingAttachments.length >= 6) {
        setFeedError("Limite de 6 anexos por publicação atingido.");
        break;
      }
      setIsUploadingFile(true);
      try {
        const uploaded = await uploadFeedAttachment(workspaceId, file);
        setPendingAttachments((prev) => [...prev, uploaded]);
      } catch (err: unknown) {
        const msg =
          (err as { response?: { data?: { message?: string } } })?.response?.data?.message ||
          `Falha ao enviar o arquivo "${file.name}".`;
        setFeedError(msg);
      } finally {
        setIsUploadingFile(false);
      }
    }
    e.target.value = "";
  };

  const handlePublish = (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId) return;
    if (!content.trim() && pendingAttachments.length === 0) {
      setFeedError("Escreva uma mensagem ou adicione um anexo antes de publicar.");
      return;
    }
    createPostMutation.mutate();
  };

  const startEditingPost = (post: ProfileFeedPost) => {
    setEditingPostId(post.id);
    setEditingContent(post.content);
    setEditingVisibility(post.visibility);
  };

  const handleAddComment = (e: React.FormEvent, postId: string) => {
    e.preventDefault();
    const draft = (commentDrafts[postId] || "").trim();
    if (!draft) return;
    createCommentMutation.mutate({ postId, text: draft });
  };

  if (!activeWorkspace) {
    return (
      <div className="mt-5">
        <EmptyState
          icon={<IconNews size={28} />}
          title="Selecione um workspace"
          description="Escolha um workspace ativo na barra superior para visualizar e publicar no seu Meu Feed."
        />
      </div>
    );
  }

  const entries: ProfileFeedEntry[] = feedQuery.data?.items || [];

  return (
    <div className="mt-5 space-y-6">
      {/* Compositor de Publicação */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-full bg-primary/10 text-primary font-bold text-xs flex items-center justify-center shrink-0 border border-primary/20 overflow-hidden">
              {user?.avatar_url ? (
                <img
                  src={withProfileAuthMediaUrl(user.avatar_url)}
                  alt={user.full_name}
                  className="h-full w-full object-cover"
                />
              ) : (
                <span>{getInitials(user?.full_name)}</span>
              )}
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold leading-tight text-foreground truncate">
                {user?.full_name || "Minha Conta"}
              </p>
              <p className="text-xs text-muted-foreground leading-tight mt-0.5 truncate">
                {[user?.job_title, user?.department, activeWorkspace.name]
                  .filter(Boolean)
                  .join(" • ")}
              </p>
            </div>
          </div>
        </CardHeader>

        <CardContent>
          <form onSubmit={handlePublish} className="space-y-3">
            {feedError && (
              <div className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                <IconAlertTriangle size={14} className="shrink-0 mt-0.5" />
                <span>{feedError}</span>
              </div>
            )}

            <div>
              <label
                htmlFor="profile-feed-composer"
                className="text-xs font-normal text-muted-foreground block mb-1.5"
              >
                Compartilhar atualização no workspace
              </label>
              <textarea
                id="profile-feed-composer"
                rows={3}
                maxLength={4000}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="O que você está construindo ou acompanhando hoje neste workspace?"
                className="flex w-full rounded-[var(--sf-radius,0.375rem)] border border-input bg-background px-3 py-2 text-xs text-foreground shadow-2xs transition-colors placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              />
            </div>

            {pendingAttachments.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {pendingAttachments.map((att) => (
                  <div
                    key={att.storage_file_id}
                    className="flex items-center justify-between gap-2 rounded-md border border-border bg-muted/40 p-2"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      {isImageMime(att.mime_type) ? (
                        <img
                          src={withProfileAuthMediaUrl(att.file_url)}
                          alt={att.file_name}
                          className="h-10 w-10 rounded object-cover border border-border shrink-0"
                        />
                      ) : (
                        <div className="h-10 w-10 rounded bg-background border border-border flex items-center justify-center shrink-0 text-muted-foreground">
                          <IconFile size={16} />
                        </div>
                      )}
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-foreground truncate">
                          {att.file_name}
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          {formatBytes(att.size_bytes)}
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setPendingAttachments((prev) =>
                          prev.filter((item) => item.storage_file_id !== att.storage_file_id)
                        )
                      }
                      aria-label={`Remover anexo ${att.file_name}`}
                      className="h-7 w-7 rounded-md inline-flex items-center justify-center text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors"
                    >
                      <IconX size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <div className="flex items-center gap-2 flex-wrap">
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept="image/png,image/jpeg,image/webp,image/gif,application/pdf,text/plain,.csv,.json,.md"
                  onChange={handleAttachmentSelect}
                  className="hidden"
                  aria-label="Selecionar imagem ou documento para o Meu Feed"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={isUploadingFile}
                  onClick={() => fileInputRef.current?.click()}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconPhoto size={14} />
                  <span>{isUploadingFile ? "Enviando anexo..." : "Anexar imagem/arquivo"}</span>
                </Button>

                <div className="flex items-center gap-1.5">
                  <label
                    htmlFor="profile-feed-visibility"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    Visibilidade:
                  </label>
                  <select
                    id="profile-feed-visibility"
                    value={visibility}
                    onChange={(e) =>
                      setVisibility(e.target.value as "workspace" | "private")
                    }
                    className="h-8 rounded-[var(--sf-radius,0.375rem)] border border-input bg-background px-2 text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                  >
                    <option value="workspace">Workspace (Intranet)</option>
                    <option value="private">Somente eu (Privado)</option>
                  </select>
                </div>
              </div>

              <Button
                type="submit"
                size="sm"
                disabled={createPostMutation.isPending || isUploadingFile}
                className="h-8 text-xs gap-1.5"
              >
                <IconSend size={14} />
                <span>
                  {createPostMutation.isPending ? "Publicando..." : "Publicar"}
                </span>
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Filtros da Linha do Tempo Híbrida */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex items-center rounded-md border border-border bg-card p-1 gap-1"
          role="tablist"
          aria-label="Filtrar linha do tempo do Meu Feed"
        >
          {SOURCE_FILTERS.map((item) => {
            const active = source === item.value;
            return (
              <button
                key={item.value}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setSource(item.value)}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors ${
                  active
                    ? "bg-primary text-primary-foreground shadow-2xs"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted/60"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>

        {feedQuery.data && (
          <p className="text-xs text-muted-foreground">
            {feedQuery.data.total_posts}{" "}
            {feedQuery.data.total_posts === 1 ? "publicação" : "publicações"} •{" "}
            {feedQuery.data.total_activities}{" "}
            {feedQuery.data.total_activities === 1
              ? "atividade recente"
              : "atividades recentes"}
          </p>
        )}
      </div>

      {/* Linha do Tempo Híbrida */}
      {feedQuery.isLoading ? (
        <div className="flex justify-center py-10">
          <div className="h-7 w-7 animate-spin rounded-full border-4 border-primary border-t-transparent" />
        </div>
      ) : entries.length === 0 ? (
        <EmptyState
          icon={<IconNews size={28} />}
          title="Nenhuma entrada no Meu Feed ainda"
          description="Publique uma atualização acima ou realize ações no workspace para acompanhar sua linha do tempo."
        />
      ) : (
        <div className="space-y-4">
          {entries.map((entry) => {
            if (entry.kind === "activity" && entry.activity) {
              const act = entry.activity;
              return (
                <Card key={entry.id} className="bg-card/70 border-border">
                  <CardContent className="py-3.5 px-4 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="h-8 w-8 rounded-full bg-muted flex items-center justify-center shrink-0 text-primary">
                        <IconActivity size={16} />
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-foreground">
                          {act.action_label}
                        </p>
                        <p className="text-[11px] text-muted-foreground mt-0.5 truncate">
                          Evento de sistema • {act.resource_type} ({act.action})
                        </p>
                      </div>
                    </div>
                    <span className="text-[11px] text-muted-foreground shrink-0">
                      {formatDateTimePtBr(act.created_at)}
                    </span>
                  </CardContent>
                </Card>
              );
            }

            if (entry.kind === "post" && entry.post) {
              const post = entry.post;
              const isEditing = editingPostId === post.id;
              const draftComment = commentDrafts[post.id] || "";

              return (
                <Card key={entry.id} className="border-border">
                  <CardHeader className="pb-2.5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="h-8 w-8 rounded-full bg-primary/10 text-primary font-bold text-[11px] flex items-center justify-center shrink-0 border border-primary/20 overflow-hidden">
                          {post.author.avatar_url ? (
                            <img
                              src={withProfileAuthMediaUrl(post.author.avatar_url)}
                              alt={post.author.full_name}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <span>{getInitials(post.author.full_name)}</span>
                          )}
                        </div>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-semibold text-foreground">
                              {post.author.full_name}
                            </span>
                            {post.author.job_title && (
                              <span className="text-[11px] text-muted-foreground">
                                • {post.author.job_title}
                                {post.author.department ? ` (${post.author.department})` : ""}
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 text-[11px] text-muted-foreground mt-0.5">
                            <span>{formatDateTimePtBr(post.created_at)}</span>
                            <span>•</span>
                            <span className="inline-flex items-center gap-1">
                              {post.visibility === "private" ? (
                                <>
                                  <IconLock size={12} />
                                  <span>Privado</span>
                                </>
                              ) : (
                                <>
                                  <IconUsers size={12} />
                                  <span>Workspace</span>
                                </>
                              )}
                            </span>
                          </div>
                        </div>
                      </div>

                      {(post.can_edit || post.can_delete) && (
                        <ActionMenu align="right" title="Ações da publicação">
                          {post.can_edit && (
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              label="Editar"
                              onClick={() => startEditingPost(post)}
                            />
                          )}
                          {post.can_delete && (
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              label="Excluir"
                              variant="danger"
                              onClick={() => deletePostMutation.mutate(post.id)}
                            />
                          )}
                        </ActionMenu>
                      )}
                    </div>
                  </CardHeader>

                  <CardContent className="space-y-3">
                    {isEditing ? (
                      <div className="space-y-2.5 rounded-md border border-border bg-muted/30 p-3">
                        <textarea
                          rows={3}
                          value={editingContent}
                          onChange={(e) => setEditingContent(e.target.value)}
                          className="flex w-full rounded-[var(--sf-radius,0.375rem)] border border-input bg-background px-3 py-2 text-xs text-foreground"
                        />
                        <div className="flex items-center justify-between gap-2 flex-wrap">
                          <select
                            value={editingVisibility}
                            onChange={(e) =>
                              setEditingVisibility(e.target.value as "workspace" | "private")
                            }
                            className="h-8 rounded-[var(--sf-radius,0.375rem)] border border-input bg-background px-2 text-xs text-foreground"
                          >
                            <option value="workspace">Workspace (Intranet)</option>
                            <option value="private">Somente eu (Privado)</option>
                          </select>
                          <div className="flex items-center gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              onClick={() => setEditingPostId(null)}
                            >
                              Cancelar
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              disabled={updatePostMutation.isPending}
                              onClick={() =>
                                updatePostMutation.mutate({
                                  postId: post.id,
                                  nextContent: editingContent.trim(),
                                  nextVisibility: editingVisibility,
                                })
                              }
                            >
                              Salvar edição
                            </Button>
                          </div>
                        </div>
                      </div>
                    ) : (
                      post.content && (
                        <p className="text-sm text-foreground whitespace-pre-wrap leading-relaxed">
                          {post.content}
                        </p>
                      )
                    )}

                    {/* Anexos da Publicação */}
                    {post.attachments.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                        {post.attachments.map((att) => {
                          const mediaUrl = withProfileAuthMediaUrl(att.file_url);
                          if (isImageMime(att.mime_type)) {
                            return (
                              <a
                                key={att.id || att.storage_file_id}
                                href={mediaUrl}
                                target="_blank"
                                rel="noreferrer"
                                className="block overflow-hidden rounded-md border border-border bg-muted/20 hover:opacity-95 transition-opacity"
                              >
                                <img
                                  src={mediaUrl}
                                  alt={att.file_name}
                                  className="w-full max-h-64 object-cover"
                                />
                              </a>
                            );
                          }
                          return (
                            <a
                              key={att.id || att.storage_file_id}
                              href={mediaUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="flex items-center gap-2.5 rounded-md border border-border bg-muted/30 px-3 py-2 hover:bg-muted/60 transition-colors"
                            >
                              <IconPaperclip size={15} className="text-primary shrink-0" />
                              <div className="min-w-0">
                                <p className="text-xs font-medium text-foreground truncate">
                                  {att.file_name}
                                </p>
                                <p className="text-[11px] text-muted-foreground">
                                  {formatBytes(att.size_bytes)}
                                </p>
                              </div>
                            </a>
                          );
                        })}
                      </div>
                    )}

                    {/* Barra de Ações (Curtida + Comentários) */}
                    <div className="flex items-center gap-4 border-t border-border pt-2.5">
                      <button
                        type="button"
                        onClick={() => likePostMutation.mutate(post.id)}
                        className={`inline-flex items-center gap-1.5 text-xs font-medium transition-colors ${
                          post.liked_by_me
                            ? "text-primary"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {post.liked_by_me ? (
                          <IconHeartFilled size={15} />
                        ) : (
                          <IconHeart size={15} />
                        )}
                        <span>
                          {post.likes_count > 0
                            ? `Curtir (${post.likes_count})`
                            : "Curtir"}
                        </span>
                      </button>

                      <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                        <IconMessageCircle size={15} />
                        <span>
                          {post.comments_count}{" "}
                          {post.comments_count === 1 ? "comentário" : "comentários"}
                        </span>
                      </span>
                    </div>

                    {/* Lista de Comentários + Novo Comentário */}
                    {post.comments.length > 0 && (
                      <div className="space-y-2 rounded-md bg-muted/30 p-3">
                        {post.comments.map((comment) => (
                          <div
                            key={comment.id}
                            className="flex items-start justify-between gap-2 text-xs"
                          >
                            <div className="min-w-0">
                              <span className="font-semibold text-foreground mr-1.5">
                                {comment.author.full_name}
                              </span>
                              <span className="text-foreground break-words">
                                {comment.content}
                              </span>
                              <p className="text-[10px] text-muted-foreground mt-0.5">
                                {formatDateTimePtBr(comment.created_at)}
                              </p>
                            </div>
                            {comment.can_delete && (
                              <button
                                type="button"
                                onClick={() =>
                                  deleteCommentMutation.mutate({
                                    postId: post.id,
                                    commentId: comment.id,
                                  })
                                }
                                title="Excluir comentário"
                                className="text-muted-foreground hover:text-destructive p-1 rounded shrink-0"
                              >
                                <IconTrash size={13} />
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    <form
                      onSubmit={(e) => handleAddComment(e, post.id)}
                      className="flex items-center gap-2"
                    >
                      <input
                        type="text"
                        value={draftComment}
                        onChange={(e) =>
                          setCommentDrafts((prev) => ({
                            ...prev,
                            [post.id]: e.target.value,
                          }))
                        }
                        placeholder="Escreva um comentário..."
                        className="flex-1 h-8 rounded-[var(--sf-radius,0.375rem)] border border-input bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                      />
                      <Button
                        type="submit"
                        size="sm"
                        variant="outline"
                        disabled={!draftComment.trim() || createCommentMutation.isPending}
                        className="h-8 text-xs shrink-0"
                      >
                        Comentar
                      </Button>
                    </form>
                  </CardContent>
                </Card>
              );
            }

            return null;
          })}
        </div>
      )}
    </div>
  );
};
