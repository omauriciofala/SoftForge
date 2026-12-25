import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ComponentPropsPopover } from "./ComponentPropsPopover";
import { SwapComponentAction } from "./SwapComponentAction";
import { buildMutationKey, parseDesignLoc, type DesignMutationItem } from "./types";

const LEGACY_SWAP_TAGS = new Set(["button", "input", "select", "table"]);

interface InlineTextEditState {
  el: HTMLElement;
  loc: string;
  original: string;
  value: string;
  rect: DOMRect;
}

export interface DesignModeOverlayProps {
  active: boolean;
  mutations: Map<string, DesignMutationItem>;
  onQueueMutation: (item: DesignMutationItem, targetDom?: HTMLElement | null) => void;
  onNotify: (kind: "info" | "warning" | "error" | "success", message: string) => void;
}

function isInsideDesignUi(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(target.closest('[data-sf-design-ui="true"]'));
}

function findLocTarget(target: EventTarget | null): HTMLElement | null {
  if (!(target instanceof HTMLElement)) return null;
  if (isInsideDesignUi(target)) return null;
  const main = target.closest("main");
  if (!main) return null;
  return target.closest<HTMLElement>("[data-sf-loc]");
}

export const DesignModeOverlay: React.FC<DesignModeOverlayProps> = ({
  active,
  mutations,
  onQueueMutation,
  onNotify,
}) => {
  const [hoveredEl, setHoveredEl] = useState<HTMLElement | null>(null);
  const [hoverRect, setHoverRect] = useState<DOMRect | null>(null);
  const [selectedCompEl, setSelectedCompEl] = useState<HTMLElement | null>(null);
  const [selectedLegacyEl, setSelectedLegacyEl] = useState<HTMLElement | null>(null);
  const [inlineEdit, setInlineEdit] = useState<InlineTextEditState | null>(null);

  useEffect(() => {
    if (!active) {
      setHoveredEl(null);
      setHoverRect(null);
      setSelectedCompEl(null);
      setSelectedLegacyEl(null);
      setInlineEdit(null);
      return;
    }

    const handleMouseMove = (e: MouseEvent) => {
      const locEl = findLocTarget(e.target);
      if (!locEl) {
        setHoveredEl(null);
        setHoverRect(null);
        return;
      }
      setHoveredEl(locEl);
      setHoverRect(locEl.getBoundingClientRect());
    };

    const handleClick = (e: MouseEvent) => {
      if (isInsideDesignUi(e.target)) return;
      const locEl = findLocTarget(e.target);
      if (!locEl) {
        setSelectedCompEl(null);
        return;
      }
      e.preventDefault();
      e.stopPropagation();

      const compEl =
        locEl.getAttribute("data-sf-comp") !== null
          ? locEl
          : locEl.closest<HTMLElement>("[data-sf-comp]");
      const tagLower = locEl.tagName.toLowerCase();
      if (
        locEl.getAttribute("data-sf-comp") === null &&
        LEGACY_SWAP_TAGS.has(tagLower) &&
        (!compEl || !compEl.contains(locEl))
      ) {
        setSelectedCompEl(null);
        setSelectedLegacyEl(locEl);
      } else if (compEl && compEl.closest("main")) {
        setSelectedLegacyEl(null);
        setSelectedCompEl(compEl);
      } else {
        setSelectedCompEl(null);
        setSelectedLegacyEl(null);
      }
    };

    const handleDoubleClick = (e: MouseEvent) => {
      if (isInsideDesignUi(e.target)) return;
      const locEl = findLocTarget(e.target);
      if (!locEl) return;

      e.preventDefault();
      e.stopPropagation();

      if (locEl.getAttribute("data-sf-dynamic") === "true") {
        onNotify(
          "warning",
          "Dado dinâmico da API — protegido contra edição estática."
        );
        return;
      }

      const loc = locEl.getAttribute("data-sf-loc") || "";
      if (!parseDesignLoc(loc)) return;

      const text = (locEl.textContent || "").trim();
      setSelectedCompEl(null);
      setInlineEdit({
        el: locEl,
        loc,
        original: text,
        value: text,
        rect: locEl.getBoundingClientRect(),
      });
    };

    document.addEventListener("mousemove", handleMouseMove, true);
    document.addEventListener("click", handleClick, true);
    document.addEventListener("dblclick", handleDoubleClick, true);

    return () => {
      document.removeEventListener("mousemove", handleMouseMove, true);
      document.removeEventListener("click", handleClick, true);
      document.removeEventListener("dblclick", handleDoubleClick, true);
    };
  }, [active, onNotify]);

  if (!active || typeof document === "undefined") return null;

  const commitInlineEdit = () => {
    if (!inlineEdit) return;
    const parsed = parseDesignLoc(inlineEdit.loc);
    const nextVal = inlineEdit.value;
    if (parsed && nextVal !== inlineEdit.original) {
      onQueueMutation(
        {
          id: buildMutationKey(inlineEdit.loc, "text"),
          loc: inlineEdit.loc,
          file: parsed.file,
          line: parsed.line,
          col: parsed.col,
          kind: "text",
          value: nextVal,
          expectedOriginal: inlineEdit.original,
          elementLabel: inlineEdit.el.getAttribute("data-sf-comp") || inlineEdit.el.tagName.toLowerCase(),
          componentName: inlineEdit.el.getAttribute("data-sf-comp") || undefined,
        },
        inlineEdit.el
      );
    }
    setInlineEdit(null);
  };

  const hoveredLabel = hoveredEl
    ? hoveredEl.getAttribute("data-sf-comp") ||
      hoveredEl.tagName.toLowerCase()
    : "";
  const hoveredDynamic = hoveredEl?.getAttribute("data-sf-dynamic") === "true";

  return (
    <>
      {hoverRect &&
        hoveredEl &&
        !inlineEdit &&
        createPortal(
          <div
            data-sf-design-ui="true"
            className="pointer-events-none fixed z-[60] rounded border-2 transition-all duration-75"
            style={{
              top: hoverRect.top - 2,
              left: hoverRect.left - 2,
              width: hoverRect.width + 4,
              height: hoverRect.height + 4,
              borderColor: hoveredDynamic
                ? "rgba(245, 158, 11, 0.9)"
                : "rgba(37, 99, 235, 0.85)",
              backgroundColor: hoveredDynamic
                ? "rgba(245, 158, 11, 0.08)"
                : "rgba(37, 99, 235, 0.06)",
            }}
          >
            <div
              className={`absolute -top-5 left-0 px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold whitespace-nowrap shadow ${
                hoveredDynamic
                  ? "bg-amber-500 text-slate-950"
                  : "bg-primary text-primary-foreground"
              }`}
            >
              {hoveredDynamic ? `${hoveredLabel} (dinâmico)` : hoveredLabel}
            </div>
          </div>,
          document.body
        )}

      {inlineEdit &&
        createPortal(
          <div
            data-sf-design-ui="true"
            data-testid="design-mode-inline-editor"
            style={{
              top: Math.max(8, inlineEdit.rect.top - 4),
              left: Math.max(8, inlineEdit.rect.left - 4),
              minWidth: Math.max(180, inlineEdit.rect.width + 24),
            }}
            className="fixed z-[75] flex items-center gap-1 rounded-md border-2 border-primary bg-card p-1 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              autoFocus
              type="text"
              value={inlineEdit.value}
              onChange={(e) =>
                setInlineEdit((prev) =>
                  prev ? { ...prev, value: e.target.value } : null
                )
              }
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitInlineEdit();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  setInlineEdit(null);
                }
              }}
              onBlur={commitInlineEdit}
              className="h-7 flex-1 rounded bg-background px-2 text-xs text-foreground focus:outline-none"
            />
          </div>,
          document.body
        )}

      {selectedCompEl && !inlineEdit && (
        <ComponentPropsPopover
          targetEl={selectedCompEl}
          mutations={mutations}
          onQueueMutation={onQueueMutation}
          onClose={() => setSelectedCompEl(null)}
        />
      )}

      {selectedLegacyEl && !inlineEdit && (
        <SwapComponentAction
          targetEl={selectedLegacyEl}
          onClose={() => setSelectedLegacyEl(null)}
          onNotify={onNotify}
        />
      )}
    </>
  );
};
