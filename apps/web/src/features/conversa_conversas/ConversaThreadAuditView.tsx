import React, { useCallback, useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useBreadcrumbTrail } from "@/core/router/breadcrumb";
import { parseAppRouteSegments } from "@/features/registry";
import {
  type AuditThreadDetail,
  ConversaThreadAuditModal,
} from "./ConversaThreadAuditModal";

export { FEATURE_META } from "./meta";

export const ConversaThreadAuditView: React.FC = () => {
  const { segments, navigate } = useRouter();
  const [loadedThread, setLoadedThread] = useState<AuditThreadDetail | null>(null);

  const parsedRoute = useMemo(
    () => parseAppRouteSegments(segments || []),
    [segments]
  );
  const isAuditRoute = useMemo(() => {
    const slice = (parsedRoute.sliceSegment || "").toLowerCase();
    return (
      slice === "conversas" ||
      slice === "conversa-auditoria" ||
      slice === "auditoria-conversa"
    );
  }, [parsedRoute.sliceSegment]);
  const threadRef = isAuditRoute ? parsedRoute.restSegments[0]?.trim() || null : null;

  useEffect(() => {
    if (isAuditRoute && !threadRef) {
      navigate("/crm/inbox", { replace: true });
    }
  }, [isAuditRoute, threadRef, navigate]);

  const auditTrail = useMemo(
    () =>
      threadRef
        ? [
            {
              label: loadedThread
                ? `${loadedThread.code} · ${loadedThread.contact_name}`
                : threadRef.toUpperCase(),
            },
          ]
        : [],
    [threadRef, loadedThread]
  );
  useBreadcrumbTrail(auditTrail);

  const handleCloseStandalone = useCallback(() => {
    if (loadedThread && !loadedThread.closed_at && loadedThread.status === "open") {
      navigate(`/crm/inbox?thread=${encodeURIComponent(loadedThread.code || loadedThread.id)}`);
    } else {
      navigate("/crm/inbox");
    }
  }, [loadedThread, navigate]);

  return (
    <div data-testid="conversa-thread-audit-page">
      <PageHeader
        title={
          loadedThread
            ? `Conversa ${loadedThread.code} — ${loadedThread.contact_name}`
            : `Conversa ${threadRef || ""}`
        }
        subtitle="Auditoria completa, linha do tempo e mídias desta conversa."
      />
      <ConversaThreadAuditModal
        open={Boolean(threadRef)}
        threadRef={threadRef}
        sourceContext="standalone"
        onThreadLoaded={setLoadedThread}
        onClose={handleCloseStandalone}
      />
    </div>
  );
};
export default ConversaThreadAuditView;
