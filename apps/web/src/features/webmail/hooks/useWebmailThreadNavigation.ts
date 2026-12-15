import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { WebmailThreadSummary } from "../webmailApi";

export type ThreadEntryMessageMode = "latest" | "oldest";

export interface SelectedThreadRef {
  accountId: string;
  threadId: string;
}

export interface UseWebmailThreadNavigationOptions {
  threads: WebmailThreadSummary[];
  selectedThreadRef: SelectedThreadRef | null;
  hasMore: boolean;
  isLoadingMore: boolean;
  onLoadMore: () => void;
  onSelectThread: (item: WebmailThreadSummary) => void;
  onClearSelection: () => void;
}

interface PendingAdvanceState {
  fromKey: string;
  prevLength: number;
  sawLoading: boolean;
  fallbackIndex?: number;
}

function getThreadKey(accountId: string, threadId: string): string {
  return `${accountId}:${threadId}`;
}

/**
 * Gerencia navegação contínua entre conversas da lista ativa no Webmail,
 * incluindo auto-paginação (`hasMore`), simetria de leitura (`entryMessage`),
 * rolagem automática na lista lateral e avanço pós-remoção/triagem.
 */
export function useWebmailThreadNavigation({
  threads,
  selectedThreadRef,
  hasMore,
  isLoadingMore,
  onLoadMore,
  onSelectThread,
  onClearSelection,
}: UseWebmailThreadNavigationOptions) {
  const [entryMessage, setEntryMessage] = useState<ThreadEntryMessageMode>("latest");
  const [loadingNextBatch, setLoadingNextBatch] = useState(false);

  const lastKnownIndexRef = useRef<number | null>(null);
  const pendingAdvanceRef = useRef<PendingAdvanceState | null>(null);

  const selectedKey = selectedThreadRef
    ? getThreadKey(selectedThreadRef.accountId, selectedThreadRef.threadId)
    : null;

  const currentIndex = useMemo(() => {
    if (!selectedThreadRef) return -1;
    return threads.findIndex(
      (item) =>
        item.account_id === selectedThreadRef.accountId &&
        item.thread_id === selectedThreadRef.threadId
    );
  }, [selectedThreadRef, threads]);

  useEffect(() => {
    if (!selectedThreadRef) {
      lastKnownIndexRef.current = null;
      pendingAdvanceRef.current = null;
      setLoadingNextBatch(false);
      return;
    }
    if (currentIndex >= 0) {
      lastKnownIndexRef.current = currentIndex;
    }
  }, [currentIndex, selectedThreadRef]);

  const { prevThread, nextThread } = useMemo(() => {
    if (!selectedThreadRef || threads.length === 0) {
      return { prevThread: null, nextThread: null };
    }
    if (currentIndex >= 0) {
      return {
        prevThread: currentIndex > 0 ? threads[currentIndex - 1] : null,
        nextThread: currentIndex + 1 < threads.length ? threads[currentIndex + 1] : null,
      };
    }
    // Caso a conversa recém-lida tenha saído da lista (ex.: filtro "Não lidos"),
    // preserva a posição aproximada para manter ← e → operacionais.
    const fallbackIdx = Math.max(0, lastKnownIndexRef.current ?? 0);
    const boundedIdx = Math.min(fallbackIdx, threads.length - 1);
    return {
      prevThread: fallbackIdx > 0 ? threads[Math.min(fallbackIdx - 1, threads.length - 1)] : null,
      nextThread: threads[boundedIdx] ?? null,
    };
  }, [currentIndex, selectedThreadRef, threads]);

  const clearPendingAdvance = useCallback(() => {
    pendingAdvanceRef.current = null;
    setLoadingNextBatch(false);
  }, []);

  useEffect(() => {
    const pending = pendingAdvanceRef.current;
    if (!pending) return;

    if (pending.fromKey) {
      const fromIdx = threads.findIndex(
        (item) => getThreadKey(item.account_id, item.thread_id) === pending.fromKey
      );
      if (fromIdx >= 0 && fromIdx + 1 < threads.length) {
        clearPendingAdvance();
        setEntryMessage("latest");
        onSelectThread(threads[fromIdx + 1]);
        return;
      }
    }

    if (threads.length > pending.prevLength) {
      const targetIndex =
        pending.fallbackIndex !== undefined
          ? Math.min(pending.fallbackIndex, threads.length - 1)
          : pending.prevLength;
      const target = threads[targetIndex];
      clearPendingAdvance();
      if (target) {
        setEntryMessage("latest");
        onSelectThread(target);
      } else {
        onClearSelection();
      }
      return;
    }

    if (isLoadingMore) {
      pending.sawLoading = true;
      return;
    }

    if (pending.sawLoading || !hasMore) {
      if (pending.fallbackIndex !== undefined) {
        clearPendingAdvance();
        if (threads.length > 0) {
          const fallbackTarget = threads[Math.min(pending.fallbackIndex, threads.length - 1)];
          setEntryMessage("latest");
          onSelectThread(fallbackTarget);
        } else {
          onClearSelection();
        }
        return;
      }
      clearPendingAdvance();
    }
  }, [clearPendingAdvance, hasMore, isLoadingMore, onClearSelection, onSelectThread, threads]);

  useEffect(() => {
    if (!selectedKey || typeof document === "undefined") return;
    const nodes = document.querySelectorAll<HTMLElement>("[data-webmail-thread-key]");
    for (const node of nodes) {
      if (node.getAttribute("data-webmail-thread-key") === selectedKey) {
        if (typeof node.scrollIntoView === "function") {
          node.scrollIntoView({ block: "nearest", behavior: "smooth" });
        }
        break;
      }
    }
  }, [selectedKey]);

  const selectThreadFromList = useCallback(
    (item: WebmailThreadSummary) => {
      clearPendingAdvance();
      setEntryMessage("latest");
      onSelectThread(item);
    },
    [clearPendingAdvance, onSelectThread]
  );

  const goNextThread = useCallback(() => {
    if (loadingNextBatch) return;
    if (nextThread) {
      clearPendingAdvance();
      setEntryMessage("latest");
      onSelectThread(nextThread);
      return;
    }
    if (hasMore && selectedKey) {
      pendingAdvanceRef.current = {
        fromKey: selectedKey,
        prevLength: threads.length,
        sawLoading: isLoadingMore,
      };
      setLoadingNextBatch(true);
      onLoadMore();
    }
  }, [
    clearPendingAdvance,
    hasMore,
    isLoadingMore,
    loadingNextBatch,
    nextThread,
    onLoadMore,
    onSelectThread,
    selectedKey,
    threads.length,
  ]);

  const goPrevThread = useCallback(() => {
    if (loadingNextBatch || !prevThread) return;
    clearPendingAdvance();
    setEntryMessage("oldest");
    onSelectThread(prevThread);
  }, [clearPendingAdvance, loadingNextBatch, onSelectThread, prevThread]);

  const advanceAfterRemoval = useCallback(
    (accountId: string, threadId: string) => {
      clearPendingAdvance();
      let idx = threads.findIndex(
        (item) => item.account_id === accountId && item.thread_id === threadId
      );
      if (idx === -1 && lastKnownIndexRef.current !== null) {
        idx = lastKnownIndexRef.current;
      }

      if (idx >= 0 && idx + 1 < threads.length) {
        setEntryMessage("latest");
        onSelectThread(threads[idx + 1]);
        return;
      }

      if (hasMore && idx >= 0) {
        pendingAdvanceRef.current = {
          fromKey: "",
          prevLength: threads.length,
          sawLoading: isLoadingMore,
          fallbackIndex: idx,
        };
        setLoadingNextBatch(true);
        onLoadMore();
        return;
      }

      if (idx > 0 && idx - 1 < threads.length) {
        setEntryMessage("latest");
        onSelectThread(threads[idx - 1]);
        return;
      }

      onClearSelection();
    },
    [clearPendingAdvance, hasMore, isLoadingMore, onClearSelection, onLoadMore, onSelectThread, threads]
  );

  const canGoPrevThread = Boolean(prevThread);
  const canGoNextThread = Boolean(nextThread) || (Boolean(selectedThreadRef) && hasMore);

  return {
    entryMessage,
    canGoPrevThread,
    canGoNextThread,
    loadingNextBatch,
    selectThreadFromList,
    goPrevThread,
    goNextThread,
    advanceAfterRemoval,
  };
}
