import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandGoogle,
  IconBrandInstagram,
  IconCheck,
  IconMessageCircle,
  IconPlus,
  IconRefresh,
  IconSend,
  IconStar,
  IconStarFilled,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { parseAppRouteSegments, type FeatureMetadata, type SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const SOCIAL_SUB_NAV: SubNavGroup[] = [
  {
    id: "canais-publicos",
    label: "Engajamento & Reputação",
    items: [
      {
        id: "comentarios",
        title: "Comentários (IG & FB)",
        summary: "Comentários públicos em posts do Instagram e Facebook",
        icon: IconBrandInstagram,
      },
      {
        id: "avaliacoes",
        title: "Avaliações (Google)",
        summary: "Reviews de 1 a 5 estrelas no Google Meu Negócio",
        icon: IconBrandGoogle,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_social",
  appId: "conversa",
  slug: "social",
  aliases: ["comentarios", "avaliacoes", "gbp", "instagram"],
  label: "Social & GBP",
  icon: IconMessageCircle,
  category: "addon",
  order: 30,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção social...",
  subNav: SOCIAL_SUB_NAV,
};

interface SocialPostItem {
  id: string;
  platform: string;
  external_post_id: string;
  caption?: string | null;
  likes_count: number;
  comments_count: number;
}

interface SocialInteractionItem {
  id: string;
  post_id?: string | null;
  post_caption?: string | null;
  platform: string;
  interaction_type: "comment" | "review";
  author_name: string;
  author_handle?: string | null;
  content: string;
  rating?: number | null;
  sentiment: string;
  status: string;
  reply_text?: string | null;
  replied_by?: string | null;
  replied_at?: string | null;
  created_at: string;
}

const STATUS_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os status" },
  { value: "pending", label: "Pendentes de resposta" },
  { value: "replied", label: "Respondidos" },
  { value: "archived", label: "Arquivados" },
];

const PLATFORM_COMMENT_OPTIONS: SearchableOption[] = [
  { value: "instagram", label: "Instagram" },
  { value: "facebook", label: "Facebook Page" },
];

const RATING_OPTIONS: SearchableOption[] = [
  { value: "5", label: "5 Estrelas (Excelente)" },
  { value: "4", label: "4 Estrelas (Muito Bom)" },
  { value: "3", label: "3 Estrelas (Regular)" },
  { value: "2", label: "2 Estrelas (Ruim)" },
  { value: "1", label: "1 Estrela (Crítico)" },
];

export const ConversaSocialView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments } = useRouter();

  const rawSub = parseAppRouteSegments(segments).subSegment;
  const activeTab: "comentarios" | "avaliacoes" =
    rawSub === "avaliacoes" ? "avaliacoes" : "comentarios";

  const [posts, setPosts] = useState<SocialPostItem[]>([]);
  const [interactions, setInteractions] = useState<SocialInteractionItem[]>([]);
  const [loading, setLoading] = useState(false);

  const [statusFilter, setStatusFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");

  // Reply state per interaction
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);

  // Create form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newPlatform, setNewPlatform] = useState("instagram");
  const [newAuthorName, setNewAuthorName] = useState("");
  const [newAuthorHandle, setNewAuthorHandle] = useState("");
  const [newContent, setNewContent] = useState("");
  const [newRating, setNewRating] = useState("5");
  const [newPostCaption, setNewPostCaption] = useState("");

  const fetchSocialData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const interactionType = activeTab === "avaliacoes" ? "review" : "comment";
      const params = new URLSearchParams({ interaction_type: interactionType });
      if (statusFilter !== "all") params.set("status", statusFilter);

      const [postsRes, interRes] = await Promise.all([
        AXIOS_INSTANCE.get<SocialPostItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/posts`
        ),
        AXIOS_INSTANCE.get<SocialInteractionItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/interactions?${params.toString()}`
        ),
      ]);
      setPosts(postsRes.data);
      setInteractions(interRes.data);
    } catch (err) {
      console.error("Erro ao carregar interações sociais:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, activeTab, statusFilter]);

  useEffect(() => {
    fetchSocialData();
  }, [fetchSocialData]);

  const filteredInteractions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return interactions;
    return interactions.filter(
      (i) =>
        i.author_name.toLowerCase().includes(q) ||
        i.content.toLowerCase().includes(q) ||
        (i.post_caption && i.post_caption.toLowerCase().includes(q))
    );
  }, [interactions, searchQuery]);

  const handleCreateInteraction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newAuthorName.trim() || !newContent.trim()) return;
    setSubmittingId("create");
    try {
      if (activeTab === "comentarios") {
        let postId: string | undefined = posts[0]?.id;
        if (newPostCaption.trim() || !postId) {
          const postRes = await AXIOS_INSTANCE.post<SocialPostItem>(
            `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/posts`,
            {
              platform: newPlatform,
              external_post_id: `POST_${Date.now()}`,
              caption:
                newPostCaption.trim() || "Publicação institucional monitorada",
            }
          );
          postId = postRes.data.id;
        }
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/interactions`,
          {
            post_id: postId,
            platform: newPlatform,
            interaction_type: "comment",
            author_name: newAuthorName.trim(),
            author_handle: newAuthorHandle.trim() || undefined,
            content: newContent.trim(),
          }
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/interactions`,
          {
            platform: "gbp",
            interaction_type: "review",
            author_name: newAuthorName.trim(),
            content: newContent.trim(),
            rating: Number(newRating) || 5,
          }
        );
      }
      setShowCreateForm(false);
      setNewAuthorName("");
      setNewAuthorHandle("");
      setNewContent("");
      setNewPostCaption("");
      await fetchSocialData();
    } catch (err) {
      console.error("Erro ao registrar interação social:", err);
    } finally {
      setSubmittingId(null);
    }
  };

  const handleReply = async (interactionId: string) => {
    const text = (replyDrafts[interactionId] || "").trim();
    if (!activeWorkspace || !text) return;
    setSubmittingId(interactionId);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/social/interactions/${interactionId}/reply`,
        { reply_text: text }
      );
      setReplyDrafts((prev) => ({ ...prev, [interactionId]: "" }));
      await fetchSocialData();
    } catch (err) {
      console.error("Erro ao responder interação:", err);
    } finally {
      setSubmittingId(null);
    }
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para gerenciar Social & Google Meu Negócio.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={
          activeTab === "avaliacoes"
            ? "Avaliações do Google Meu Negócio"
            : "Comentários Sociais (Instagram & Facebook)"
        }
        subtitle="Gestão de comentários em posts e reviews 1 a 5 estrelas."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowCreateForm((prev) => !prev)}
            >
              <IconPlus className="mr-1.5 h-4 w-4" />
              {activeTab === "avaliacoes"
                ? "Registrar Avaliação GBP"
                : "Registrar Comentário"}
            </Button>
            <Button variant="outline" size="sm" onClick={fetchSocialData}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {showCreateForm && (
        <Card className="border-primary/30 bg-primary/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              {activeTab === "avaliacoes"
                ? "Nova Avaliação do Google Meu Negócio"
                : "Novo Comentário em Publicação (Instagram / Facebook)"}
            </CardTitle>
            <CardDescription className="text-xs">
              Registre um item para homologar o fluxo de resposta pública da equipe.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleCreateInteraction}
              className="grid grid-cols-1 gap-3 md:grid-cols-5"
            >
              {activeTab === "comentarios" ? (
                <>
                  <SearchableSelect
                    options={PLATFORM_COMMENT_OPTIONS}
                    value={newPlatform}
                    onChange={setNewPlatform}
                    placeholder="Plataforma"
                  />
                  <ClearableInput
                    placeholder="Legenda do Post (opcional)"
                    value={newPostCaption}
                    onChange={(e) => setNewPostCaption(e.target.value)}
                    onClear={() => setNewPostCaption("")}
                  />
                </>
              ) : (
                <>
                  <SearchableSelect
                    options={RATING_OPTIONS}
                    value={newRating}
                    onChange={setNewRating}
                    placeholder="Nota (1 a 5)"
                  />
                  <ClearableInput
                    placeholder="Handle / Perfil (opcional)"
                    value={newAuthorHandle}
                    onChange={(e) => setNewAuthorHandle(e.target.value)}
                    onClear={() => setNewAuthorHandle("")}
                  />
                </>
              )}

              <ClearableInput
                placeholder="Nome do autor"
                value={newAuthorName}
                onChange={(e) => setNewAuthorName(e.target.value)}
                onClear={() => setNewAuthorName("")}
              />

              <ClearableInput
                placeholder={
                  activeTab === "avaliacoes"
                    ? "Texto da avaliação..."
                    : "Comentário no post..."
                }
                value={newContent}
                onChange={(e) => setNewContent(e.target.value)}
                onClear={() => setNewContent("")}
              />

              <Button
                type="submit"
                size="sm"
                disabled={submittingId === "create"}
              >
                <IconPlus className="mr-1.5 h-4 w-4" />
                Salvar
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="md:col-span-2">
          <ClearableInput
            placeholder="Filtrar por autor ou conteúdo..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onClear={() => setSearchQuery("")}
          />
        </div>
        <div>
          <SearchableSelect
            options={STATUS_OPTIONS}
            value={statusFilter}
            onChange={setStatusFilter}
            placeholder="Status"
          />
        </div>
      </div>

      {loading && filteredInteractions.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center text-xs text-muted-foreground">
            Carregando interações...
          </CardContent>
        </Card>
      ) : filteredInteractions.length === 0 ? (
        <Card>
          <CardContent className="p-6">
            <EmptyState
              icon={<IconMessageCircle className="h-5 w-5" />}
              title={
                activeTab === "avaliacoes"
                  ? "Nenhuma avaliação encontrada"
                  : "Nenhum comentário encontrado"
              }
              description="Use o botão no topo para registrar um comentário ou review de teste."
            />
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {filteredInteractions.map((item) => (
            <Card key={item.id}>
              <CardHeader className="pb-2 flex flex-row items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    {item.platform === "instagram" ? (
                      <IconBrandInstagram className="h-4 w-4 text-pink-600" />
                    ) : item.platform === "facebook" ? (
                      <IconBrandFacebook className="h-4 w-4 text-blue-600" />
                    ) : (
                      <IconBrandGoogle className="h-4 w-4 text-amber-500" />
                    )}
                    <CardTitle className="text-sm font-semibold">
                      {item.author_name}
                    </CardTitle>
                    {item.author_handle && (
                      <span className="text-xs text-muted-foreground">
                        {item.author_handle}
                      </span>
                    )}
                    {item.rating && (
                      <div className="flex items-center gap-0.5 text-amber-500">
                        {[1, 2, 3, 4, 5].map((star) =>
                          star <= (item.rating || 0) ? (
                            <IconStarFilled key={star} className="h-3.5 w-3.5" />
                          ) : (
                            <IconStar key={star} className="h-3.5 w-3.5 opacity-40" />
                          )
                        )}
                      </div>
                    )}
                  </div>
                  <CardDescription className="text-xs">
                    {item.post_caption
                      ? `Post: "${item.post_caption}"`
                      : item.platform === "gbp"
                      ? "Google Meu Negócio"
                      : item.platform}
                  </CardDescription>
                </div>

                <span
                  className={`text-xs font-medium ${
                    item.status === "replied"
                      ? "text-emerald-600 dark:text-emerald-400"
                      : "text-amber-600 dark:text-amber-400"
                  }`}
                >
                  {item.status === "replied" ? "Respondido" : "Pendente"}
                </span>
              </CardHeader>

              <CardContent className="space-y-3 pt-1">
                <p className="text-sm text-foreground">{item.content}</p>

                {item.reply_text ? (
                  <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs space-y-1">
                    <div className="flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-300">
                      <IconCheck className="h-3.5 w-3.5" />
                      <span>
                        Resposta pública enviada
                        {item.replied_by ? ` por ${item.replied_by}` : ""}:
                      </span>
                    </div>
                    <p className="text-foreground">{item.reply_text}</p>
                  </div>
                ) : (
                  <div className="flex items-center gap-2 pt-1">
                    <div className="flex-1">
                      <ClearableInput
                        placeholder="Escreva uma resposta pública..."
                        value={replyDrafts[item.id] || ""}
                        onChange={(e) =>
                          setReplyDrafts((prev) => ({
                            ...prev,
                            [item.id]: e.target.value,
                          }))
                        }
                        onClear={() =>
                          setReplyDrafts((prev) => ({ ...prev, [item.id]: "" }))
                        }
                      />
                    </div>
                    <Button
                      size="sm"
                      disabled={
                        !(replyDrafts[item.id] || "").trim() ||
                        submittingId === item.id
                      }
                      onClick={() => handleReply(item.id)}
                    >
                      <IconSend className="mr-1.5 h-4 w-4" />
                      Responder
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
};
export default ConversaSocialView;
