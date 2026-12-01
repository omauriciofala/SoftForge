import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  IconBriefcase,
  IconClock,
  IconCoffee,
  IconConfetti,
  IconHandStop,
  IconHeart,
  IconInbox,
  IconLeaf,
  IconMoodSmile,
  IconPlus,
  IconSearch,
  IconSettings,
  IconShape,
  IconStar,
  IconStarFilled,
  IconSticker,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import {
  type ConversaStickerStandaloneItem,
  useStickerLibrary,
  useToggleStickerFavorite,
} from "@/features/conversa_inbox/conversaStickersApi";
import {
  EMOJI_CATEGORIES,
  type EmojiCategoryId,
  getRecentEmojis,
  recordRecentEmoji,
  searchEmojiCatalog,
} from "@/features/conversa_inbox/components/emojiCatalogPtBr";
import { withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

export interface ChatEmojiStickerPopoverProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  mode?: "both" | "emoji-only";
  initialTab?: "emoji" | "sticker";
  align?: "left" | "right";
  recentScopeKey?: string;
  onSelectEmoji: (emoji: string) => void;
  onSelectSticker?: (sticker: { storedFileId: string; mediaUrl: string }) => void;
  onOpenPackManager?: () => void;
  onSaveReceivedSticker?: (item: ConversaStickerStandaloneItem) => void;
  canManagePacks?: boolean;
  /** Elemento externo (ex.: botão gatilho) que não deve disparar click-outside */
  ignoreOutsideRef?: React.RefObject<HTMLElement | null>;
  /** Ocupa 100% da largura útil do container pai no mobile (< 768px) */
  fullWidthMobile?: boolean;
  className?: string;
}

type StickerSubTab = "recents" | "favorites" | "received" | string;

function renderCategoryIcon(cat: EmojiCategoryId) {
  switch (cat) {
    case "smileys":
      return <IconMoodSmile size={15} stroke={1.75} />;
    case "gestures":
      return <IconHandStop size={15} stroke={1.75} />;
    case "hearts":
      return <IconHeart size={15} stroke={1.75} />;
    case "nature":
      return <IconLeaf size={15} stroke={1.75} />;
    case "food":
      return <IconCoffee size={15} stroke={1.75} />;
    case "activities":
      return <IconConfetti size={15} stroke={1.75} />;
    case "objects":
      return <IconBriefcase size={15} stroke={1.75} />;
    case "symbols":
      return <IconShape size={15} stroke={1.75} />;
  }
}

function normalizeStickerFilter(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export const ChatEmojiStickerPopover: React.FC<ChatEmojiStickerPopoverProps> = ({
  open,
  onClose,
  workspaceId,
  mode = "both",
  initialTab = "emoji",
  align = "left",
  recentScopeKey = "global",
  onSelectEmoji,
  onSelectSticker,
  onOpenPackManager,
  onSaveReceivedSticker,
  canManagePacks = true,
  ignoreOutsideRef,
  fullWidthMobile = false,
  className,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [activeTab, setActiveTab] = useState<"emoji" | "sticker">(
    mode === "emoji-only" ? "emoji" : initialTab
  );
  const [emojiSearch, setEmojiSearch] = useState("");
  const [activeEmojiCat, setActiveEmojiCat] = useState<EmojiCategoryId>("smileys");
  const [recentEmojis, setRecentEmojis] = useState<string[]>(() =>
    getRecentEmojis(recentScopeKey)
  );
  const [stickerSearch, setStickerSearch] = useState("");
  const [activeStickerTab, setActiveStickerTab] = useState<StickerSubTab>("recents");

  const libraryEnabled = open && mode === "both" && activeTab === "sticker";
  const { data: library, isLoading: loadingLibrary } = useStickerLibrary(
    workspaceId,
    libraryEnabled
  );
  const toggleFavoriteMutation = useToggleStickerFavorite(workspaceId);

  useEffect(() => {
    if (!open) return;
    setActiveTab(mode === "emoji-only" ? "emoji" : initialTab);
    setRecentEmojis(getRecentEmojis(recentScopeKey));
  }, [open, mode, initialTab, recentScopeKey]);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (ev: MouseEvent) => {
      const target = ev.target as Node;
      if (containerRef.current && containerRef.current.contains(target)) return;
      if (ignoreOutsideRef?.current && ignoreOutsideRef.current.contains(target)) return;
      onClose();
    };
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [open, onClose, ignoreOutsideRef]);

  // Se não houver recentes mas houver pacotes cadastrados, posiciona automaticamente no 1º pacote ou Recebidas
  useEffect(() => {
    if (!library) return;
    if (
      activeStickerTab === "recents" &&
      library.recents.length === 0 &&
      library.packs.length > 0
    ) {
      setActiveStickerTab(library.packs[0].id);
    } else if (
      activeStickerTab === "recents" &&
      library.recents.length === 0 &&
      library.packs.length === 0 &&
      library.received.length > 0
    ) {
      setActiveStickerTab("received");
    }
  }, [library, activeStickerTab]);

  const filteredEmojis = useMemo(() => {
    if (emojiSearch.trim()) {
      return searchEmojiCatalog(emojiSearch);
    }
    return searchEmojiCatalog("").filter((item) => item.category === activeEmojiCat);
  }, [emojiSearch, activeEmojiCat]);

  const allPackStickersAsStandalone = useMemo<ConversaStickerStandaloneItem[]>(() => {
    if (!library) return [];
    const items: ConversaStickerStandaloneItem[] = [];
    for (const pack of library.packs) {
      for (const st of pack.stickers) {
        items.push({
          stored_file_id: st.stored_file_id,
          sticker_id: st.id,
          pack_id: pack.id,
          pack_name: pack.name,
          media_url: st.media_url,
          filename: st.filename,
          label: st.label,
          emojis: st.emojis,
          keywords: st.keywords,
          is_animated: st.is_animated,
          is_favorite: st.is_favorite,
          use_count: st.use_count,
          last_used_at: st.last_used_at,
          created_at: st.created_at,
        });
      }
    }
    return items;
  }, [library]);

  const displayedStickers = useMemo<ConversaStickerStandaloneItem[]>(() => {
    if (!library) return [];
    const q = normalizeStickerFilter(stickerSearch);
    if (q) {
      const seen = new Set<string>();
      const pool = [
        ...allPackStickersAsStandalone,
        ...library.favorites,
        ...library.received,
      ];
      return pool.filter((item) => {
        if (seen.has(item.stored_file_id)) return false;
        seen.add(item.stored_file_id);
        const hay = normalizeStickerFilter(
          `${item.label || ""} ${item.keywords || ""} ${item.pack_name || ""} ${item.filename} ${(item.emojis || []).join(" ")}`
        );
        return hay.includes(q);
      });
    }

    if (activeStickerTab === "recents") return library.recents;
    if (activeStickerTab === "favorites") return library.favorites;
    if (activeStickerTab === "received") return library.received;
    const pack = library.packs.find((p) => p.id === activeStickerTab);
    if (!pack) return [];
    return pack.stickers.map((st) => ({
      stored_file_id: st.stored_file_id,
      sticker_id: st.id,
      pack_id: pack.id,
      pack_name: pack.name,
      media_url: st.media_url,
      filename: st.filename,
      label: st.label,
      emojis: st.emojis,
      keywords: st.keywords,
      is_animated: st.is_animated,
      is_favorite: st.is_favorite,
      use_count: st.use_count,
      last_used_at: st.last_used_at,
      created_at: st.created_at,
    }));
  }, [library, stickerSearch, activeStickerTab, allPackStickersAsStandalone]);

  if (!open) return null;

  const handlePickEmoji = (emoji: string) => {
    const updated = recordRecentEmoji(emoji, recentScopeKey);
    setRecentEmojis(updated);
    onSelectEmoji(emoji);
  };

  return (
    <div
      ref={containerRef}
      role="dialog"
      aria-label={mode === "both" ? "Seletor de Emojis e Figurinhas" : "Seletor de Emojis"}
      data-testid="chat-emoji-sticker-popover"
      className={cn(
        "absolute bottom-full mb-2 z-40 w-[320px] sm:w-[360px] rounded-xl border border-border bg-card shadow-xl overflow-hidden flex flex-col animate-in fade-in zoom-in-95 duration-150",
        align === "right" ? "right-0" : "left-0",
        fullWidthMobile && "max-md:left-0 max-md:right-0 max-md:w-full",
        className
      )}
    >
      {/* Abas superiores: Emojis | Figurinhas */}
      {mode === "both" && (
        <div className="flex items-center border-b border-border bg-muted/40 px-2 pt-1.5 gap-1">
          <button
            type="button"
            onClick={() => setActiveTab("emoji")}
            data-testid="popover-tab-emojis"
            className={cn(
              "flex-1 inline-flex items-center justify-center gap-1.5 py-2 text-xs font-medium border-b-2 transition-colors",
              activeTab === "emoji"
                ? "border-primary text-primary bg-card/70 rounded-t-md"
                : "border-transparent text-muted-foreground hover:text-foreground"
            )}
          >
            <IconMoodSmile size={15} stroke={1.75} />
            <span>Emojis</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("sticker")}
            data-testid="popover-tab-stickers"
            className={cn(
              "flex-1 inline-flex items-center justify-center gap-1.5 py-2 text-xs font-medium border-b-2 transition-colors",
              activeTab === "sticker"
                ? "border-primary text-primary bg-card/70 rounded-t-md"
                : "border-transparent text-muted-foreground hover:text-foreground"
            )}
          >
            <IconSticker size={15} stroke={1.75} />
            <span>Figurinhas</span>
          </button>
        </div>
      )}

      {activeTab === "emoji" ? (
        <div className="flex flex-col">
          <div className="p-2 border-b border-border/60">
            <ClearableInput
              value={emojiSearch}
              onChange={(e) => setEmojiSearch(e.target.value)}
              onClear={() => setEmojiSearch("")}
              placeholder="Buscar emoji (ex.: sorriso, cafe, ok)..."
              aria-label="Buscar emoji"
              leftIcon={<IconSearch size={14} />}
              className="h-8 text-xs"
            />
          </div>

          {!emojiSearch.trim() && (
            <div className="flex items-center justify-between border-b border-border/60 px-2 py-1 bg-muted/20">
              {EMOJI_CATEGORIES.map((cat) => (
                <button
                  key={cat.id}
                  type="button"
                  title={cat.label}
                  aria-label={cat.label}
                  onClick={() => setActiveEmojiCat(cat.id)}
                  className={cn(
                    "p-1.5 rounded-md transition-colors",
                    activeEmojiCat === cat.id
                      ? "bg-primary/15 text-primary"
                      : "text-muted-foreground hover:bg-muted hover:text-foreground"
                  )}
                >
                  {renderCategoryIcon(cat.id)}
                </button>
              ))}
            </div>
          )}

          <div className="h-[250px] overflow-y-auto p-2.5 space-y-3">
            {!emojiSearch.trim() && recentEmojis.length > 0 && activeEmojiCat === "smileys" && (
              <div className="space-y-1">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
                  Recentes
                </div>
                <div className="grid grid-cols-8 gap-0.5">
                  {recentEmojis.slice(0, 16).map((em) => (
                    <button
                      key={`rec-${em}`}
                      type="button"
                      onClick={() => handlePickEmoji(em)}
                      className="h-8 w-8 flex items-center justify-center rounded-md text-lg hover:bg-muted transition-colors"
                      title={em}
                    >
                      {em}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
                {emojiSearch.trim()
                  ? `Resultados (${filteredEmojis.length})`
                  : EMOJI_CATEGORIES.find((c) => c.id === activeEmojiCat)?.label}
              </div>
              {filteredEmojis.length === 0 ? (
                <div className="py-10 text-center text-xs text-muted-foreground">
                  Nenhum emoji encontrado para &ldquo;{emojiSearch}&rdquo;.
                </div>
              ) : (
                <div className="grid grid-cols-8 gap-0.5">
                  {filteredEmojis.map((item) => (
                    <button
                      key={`${item.category}-${item.emoji}`}
                      type="button"
                      onClick={() => handlePickEmoji(item.emoji)}
                      title={item.name}
                      aria-label={item.name}
                      className="h-8 w-8 flex items-center justify-center rounded-md text-lg hover:bg-muted transition-colors"
                    >
                      {item.emoji}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="flex flex-col">
          <div className="p-2 border-b border-border/60 flex items-center gap-1.5">
            <ClearableInput
              value={stickerSearch}
              onChange={(e) => setStickerSearch(e.target.value)}
              onClear={() => setStickerSearch("")}
              placeholder="Buscar figurinha..."
              aria-label="Buscar figurinha"
              leftIcon={<IconSearch size={14} />}
              containerClassName="flex-1"
              className="h-8 text-xs"
            />
            {canManagePacks && onOpenPackManager && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  onClose();
                  onOpenPackManager();
                }}
                title="Gerenciar pacotes de figurinhas"
                aria-label="Gerenciar pacotes"
                data-testid="popover-manage-packs-btn"
                className="h-8 px-2 text-[11px] gap-1 shrink-0"
              >
                <IconSettings size={14} />
                <span className="hidden sm:inline">Pacotes</span>
              </Button>
            )}
          </div>

          {/* Tira de sub-abas: Recentes, Favoritas, Recebidas e Pacotes */}
          <div className="flex items-center gap-1 overflow-x-auto border-b border-border/60 px-2 py-1.5 bg-muted/20 [scrollbar-width:none]">
            <button
              type="button"
              onClick={() => setActiveStickerTab("recents")}
              title="Recentes"
              aria-label="Figurinhas recentes"
              className={cn(
                "h-7 w-7 rounded-md flex items-center justify-center shrink-0 transition-colors",
                activeStickerTab === "recents"
                  ? "bg-primary/15 text-primary"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              <IconClock size={15} stroke={1.75} />
            </button>
            <button
              type="button"
              onClick={() => setActiveStickerTab("favorites")}
              title="Favoritas"
              aria-label="Figurinhas favoritas"
              className={cn(
                "h-7 w-7 rounded-md flex items-center justify-center shrink-0 transition-colors",
                activeStickerTab === "favorites"
                  ? "bg-primary/15 text-primary"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              <IconStar size={15} stroke={1.75} />
            </button>
            <button
              type="button"
              onClick={() => setActiveStickerTab("received")}
              title="Recebidas no WhatsApp"
              aria-label="Figurinhas recebidas"
              className={cn(
                "h-7 w-7 rounded-md flex items-center justify-center shrink-0 transition-colors",
                activeStickerTab === "received"
                  ? "bg-primary/15 text-primary"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              <IconInbox size={15} stroke={1.75} />
            </button>

            {library?.packs.map((pack) => (
              <button
                key={pack.id}
                type="button"
                onClick={() => setActiveStickerTab(pack.id)}
                title={`${pack.name} (${pack.stickers_count})`}
                aria-label={`Pacote ${pack.name}`}
                className={cn(
                  "h-7 min-w-[28px] px-1 rounded-md flex items-center justify-center shrink-0 border transition-colors overflow-hidden",
                  activeStickerTab === pack.id
                    ? "border-primary bg-primary/10 text-primary"
                    : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground"
                )}
              >
                {pack.cover_media_url ? (
                  <img
                    src={withAuthMediaUrl(pack.cover_media_url)}
                    alt={pack.name}
                    className="h-5 w-5 object-contain"
                  />
                ) : (
                  <span className="text-[11px] font-semibold uppercase">
                    {pack.name.slice(0, 2)}
                  </span>
                )}
              </button>
            ))}
          </div>

          <div className="h-[250px] overflow-y-auto p-2.5">
            {loadingLibrary ? (
              <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                Carregando figurinhas...
              </div>
            ) : displayedStickers.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center px-4 gap-2">
                <IconSticker size={28} className="text-muted-foreground/60" />
                <p className="text-xs text-muted-foreground">
                  {stickerSearch.trim()
                    ? "Nenhuma figurinha encontrada."
                    : activeStickerTab === "favorites"
                      ? "Você ainda não favoritou nenhuma figurinha."
                      : activeStickerTab === "recents"
                        ? "Nenhuma figurinha usada recentemente."
                        : activeStickerTab === "received"
                          ? "Nenhuma figurinha recebida no histórico ainda."
                          : "Este pacote ainda não possui figurinhas."}
                </p>
                {canManagePacks && onOpenPackManager && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      onClose();
                      onOpenPackManager();
                    }}
                    className="h-7 text-xs gap-1"
                  >
                    <IconPlus size={13} />
                    <span>Criar pacote / Subir figurinhas</span>
                  </Button>
                )}
              </div>
            ) : (
              <div className="grid grid-cols-4 gap-2">
                {displayedStickers.map((item) => (
                  <div
                    key={`${activeStickerTab}-${item.stored_file_id}`}
                    className="group relative rounded-lg border border-transparent hover:border-border hover:bg-muted/50 p-1 flex items-center justify-center transition-colors"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelectSticker?.({
                          storedFileId: item.stored_file_id,
                          mediaUrl: item.media_url,
                        });
                        onClose();
                      }}
                      title={item.label || item.filename || "Enviar figurinha"}
                      aria-label={`Enviar figurinha ${item.label || item.filename}`}
                      data-testid={`sticker-pick-${item.stored_file_id}`}
                      className="w-full aspect-square flex items-center justify-center focus-visible:outline-none"
                    >
                      <img
                        src={withAuthMediaUrl(item.media_url)}
                        alt={item.label || item.filename || "Figurinha"}
                        loading="lazy"
                        className="h-14 w-14 object-contain transition-transform group-hover:scale-105"
                      />
                    </button>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleFavoriteMutation.mutate({
                          storedFileId: item.stored_file_id,
                          isFavorite: !item.is_favorite,
                        });
                      }}
                      title={item.is_favorite ? "Remover das favoritas" : "Favoritar figurinha"}
                      aria-label={
                        item.is_favorite ? "Remover das favoritas" : "Favoritar figurinha"
                      }
                      className={cn(
                        "absolute top-0.5 right-0.5 h-5 w-5 rounded-full bg-card/90 border border-border flex items-center justify-center shadow-2xs transition-opacity",
                        item.is_favorite
                          ? "opacity-100 text-amber-500"
                          : "opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-amber-500"
                      )}
                    >
                      {item.is_favorite ? (
                        <IconStarFilled size={11} />
                      ) : (
                        <IconStar size={11} />
                      )}
                    </button>

                    {canManagePacks && !item.pack_id && onSaveReceivedSticker && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onClose();
                          onSaveReceivedSticker(item);
                        }}
                        title="Adicionar ao pacote"
                        aria-label="Adicionar ao pacote"
                        className="absolute bottom-0.5 right-0.5 h-5 w-5 rounded-full bg-card/90 border border-border text-muted-foreground hover:text-primary flex items-center justify-center shadow-2xs opacity-0 group-hover:opacity-100 transition-opacity"
                      >
                        <IconPlus size={11} />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
