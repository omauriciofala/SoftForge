import React, { useEffect, useRef } from "react";
import {
  IconBold,
  IconClearFormatting,
  IconItalic,
  IconLink,
  IconList,
  IconListNumbers,
  IconQuote,
  IconUnderline,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export interface WebmailRichTextEditorProps {
  value: string;
  onChange: (html: string, plainText: string) => void;
  placeholder?: string;
  minHeightClass?: string;
  disabled?: boolean;
}

export const WebmailRichTextEditor: React.FC<WebmailRichTextEditorProps> = ({
  value,
  onChange,
  placeholder = "Escreva sua mensagem...",
  minHeightClass = "min-h-[200px]",
  disabled = false,
}) => {
  const editorRef = useRef<HTMLDivElement | null>(null);
  const lastHtmlRef = useRef<string>(value);

  useEffect(() => {
    const el = editorRef.current;
    if (!el) return;
    if (value !== lastHtmlRef.current && el.innerHTML !== value) {
      el.innerHTML = value || "";
      lastHtmlRef.current = value || "";
    }
  }, [value]);

  const emitChange = () => {
    const el = editorRef.current;
    if (!el) return;
    const html = el.innerHTML;
    const text = (el.innerText || el.textContent || "").trim();
    lastHtmlRef.current = html;
    onChange(html, text);
  };

  const exec = (cmd: string, arg?: string) => {
    if (disabled) return;
    editorRef.current?.focus();
    try {
      document.execCommand(cmd, false, arg);
    } catch {
      // Fallback silencioso em ambientes sem execCommand completo (ex: JSDOM)
    }
    emitChange();
  };

  const handleInsertLink = () => {
    if (disabled) return;
    const url = window.prompt("Informe a URL do link (https://...):", "https://");
    if (url && /^https?:\/\//i.test(url.trim())) {
      exec("createLink", url.trim());
    }
  };

  return (
    <div className="rounded-md border border-border bg-background overflow-hidden flex flex-col">
      <div className="flex flex-wrap items-center gap-0.5 border-b border-border bg-muted/30 px-2 py-1">
        <button
          type="button"
          onClick={() => exec("bold")}
          disabled={disabled}
          title="Negrito"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconBold size={14} />
        </button>
        <button
          type="button"
          onClick={() => exec("italic")}
          disabled={disabled}
          title="Itálico"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconItalic size={14} />
        </button>
        <button
          type="button"
          onClick={() => exec("underline")}
          disabled={disabled}
          title="Sublinhado"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconUnderline size={14} />
        </button>
        <span className="mx-1 h-4 w-px bg-border" />
        <button
          type="button"
          onClick={() => exec("insertUnorderedList")}
          disabled={disabled}
          title="Lista com marcadores"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconList size={14} />
        </button>
        <button
          type="button"
          onClick={() => exec("insertOrderedList")}
          disabled={disabled}
          title="Lista numerada"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconListNumbers size={14} />
        </button>
        <button
          type="button"
          onClick={() => exec("formatBlock", "blockquote")}
          disabled={disabled}
          title="Citação"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconQuote size={14} />
        </button>
        <button
          type="button"
          onClick={handleInsertLink}
          disabled={disabled}
          title="Inserir link"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconLink size={14} />
        </button>
        <button
          type="button"
          onClick={() => exec("removeFormat")}
          disabled={disabled}
          title="Limpar formatação"
          className="h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <IconClearFormatting size={14} />
        </button>
      </div>

      <div
        ref={editorRef}
        contentEditable={!disabled}
        suppressContentEditableWarning
        role="textbox"
        aria-multiline="true"
        aria-label={placeholder}
        data-placeholder={placeholder}
        onInput={emitChange}
        onBlur={emitChange}
        className={cn(
          "px-3 py-2.5 text-sm text-foreground outline-none overflow-y-auto prose prose-sm max-w-none empty:before:content-[attr(data-placeholder)] empty:before:text-muted-foreground",
          minHeightClass,
          disabled && "opacity-60 cursor-not-allowed bg-muted/20"
        )}
      />
    </div>
  );
};
