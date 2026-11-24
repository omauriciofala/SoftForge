import * as React from "react";
import {
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconSquare,
  IconSquareCheckFilled,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export interface MarkdownRendererProps {
  /** Conteúdo em formato Markdown (GFM) a ser formatado */
  content: string;
  /** Variante visual: 'default' (fundo claro/card) ou 'inverted' (ex.: bolha primária do usuário) */
  variant?: "default" | "inverted";
  /** Densidade tipográfica: 'sm' (12-13px compacto) ou 'base' (14px leitura confortável) */
  size?: "sm" | "base";
  className?: string;
}

interface CodeBlockProps {
  language: string;
  code: string;
  inverted?: boolean;
}

const CodeBlock: React.FC<CodeBlockProps> = ({ language, code, inverted }) => {
  const [copied, setCopied] = React.useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard error
    }
  };

  return (
    <div
      className={cn(
        "my-2.5 rounded-lg border overflow-hidden shadow-2xs",
        inverted
          ? "border-primary-foreground/25 bg-black/25 text-primary-foreground"
          : "border-border bg-muted/40 text-foreground"
      )}
    >
      <div
        className={cn(
          "px-3 py-1.5 border-b flex items-center justify-between gap-2 text-[11px] font-mono",
          inverted
            ? "border-primary-foreground/20 bg-black/20 text-primary-foreground/85"
            : "border-border bg-card/70 text-muted-foreground"
        )}
      >
        <span className="uppercase tracking-wider font-semibold">
          {language || "código"}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className={cn(
            "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-sans font-medium transition-colors",
            inverted
              ? "hover:bg-white/15 text-primary-foreground"
              : "hover:bg-muted text-muted-foreground hover:text-foreground"
          )}
          title="Copiar código"
        >
          {copied ? (
            <>
              <IconCheck size={12} className={inverted ? "" : "text-primary"} />
              <span>Copiado</span>
            </>
          ) : (
            <>
              <IconCopy size={12} />
              <span>Copiar</span>
            </>
          )}
        </button>
      </div>
      <pre className="p-3 text-[0.9em] font-mono whitespace-pre-wrap break-words leading-relaxed">
        <code>{code}</code>
      </pre>
    </div>
  );
};

function isSafeUrl(url: string): boolean {
  const trimmed = url.trim().toLowerCase();
  return (
    trimmed.startsWith("http://") ||
    trimmed.startsWith("https://") ||
    trimmed.startsWith("mailto:") ||
    trimmed.startsWith("/") ||
    trimmed.startsWith("#")
  );
}

/**
 * Parser inline seguro (sem dangerouslySetInnerHTML) para GFM:
 * Suporta `código inline`, [links](url), ***negrito+itálico***, **negrito**, *itálico* e ~~riscado~~.
 */
function parseInlineMarkdown(
  text: string,
  inverted: boolean,
  keyPrefix = "in"
): React.ReactNode[] {
  if (!text) return [];

  const tokenRegex =
    /(`[^`\n]+`)|(\[([^\]]+)\]\(([^)\s]+)\))|(\*\*\*([^*]+)\*\*\*)|(\*\*([^*]+)\*\*)|(__([^_]+)__)|(\*([^*\n]+)\*)|(_([^_\n]+)_)|(~~([^~\n]+)~~)/g;

  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const key = `${keyPrefix}-${idx++}`;

    if (match[1]) {
      // Inline code: `code`
      const codeContent = match[1].slice(1, -1);
      nodes.push(
        <code
          key={key}
          className={cn(
            "px-1.5 py-0.5 rounded font-mono text-[0.88em] break-words",
            inverted
              ? "bg-black/25 text-primary-foreground border border-primary-foreground/25"
              : "bg-muted border border-border/80 text-primary font-semibold"
          )}
        >
          {codeContent}
        </code>
      );
    } else if (match[2]) {
      // Link: [label](url)
      const label = match[3];
      const href = match[4];
      if (isSafeUrl(href)) {
        const isExternal = href.startsWith("http://") || href.startsWith("https://");
        nodes.push(
          <a
            key={key}
            href={href}
            target={isExternal ? "_blank" : undefined}
            rel={isExternal ? "noopener noreferrer" : undefined}
            className={cn(
              "inline-flex items-center gap-0.5 underline underline-offset-2 font-medium transition-opacity hover:opacity-80",
              inverted ? "text-primary-foreground" : "text-primary"
            )}
          >
            <span>{parseInlineMarkdown(label, inverted, `${key}-lbl`)}</span>
            {isExternal && <IconExternalLink size={11} className="shrink-0" />}
          </a>
        );
      } else {
        nodes.push(match[0]);
      }
    } else if (match[5]) {
      // Bold + Italic: ***text***
      nodes.push(
        <strong key={key} className="font-bold italic">
          {parseInlineMarkdown(match[6], inverted, `${key}-bi`)}
        </strong>
      );
    } else if (match[7] || match[9]) {
      // Bold: **text** or __text__
      const inner = match[8] || match[10];
      nodes.push(
        <strong
          key={key}
          className={cn(
            "font-semibold",
            inverted ? "text-primary-foreground" : "text-foreground"
          )}
        >
          {parseInlineMarkdown(inner, inverted, `${key}-b`)}
        </strong>
      );
    } else if (match[11] || match[13]) {
      // Italic: *text* or _text_
      const inner = match[12] || match[14];
      nodes.push(
        <em key={key} className="italic">
          {parseInlineMarkdown(inner, inverted, `${key}-i`)}
        </em>
      );
    } else if (match[15]) {
      // Strikethrough: ~~text~~
      nodes.push(
        <del key={key} className="line-through opacity-75">
          {parseInlineMarkdown(match[16], inverted, `${key}-s`)}
        </del>
      );
    }

    lastIndex = tokenRegex.lastIndex;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

function parseTableCells(line: string): string[] {
  const trimmed = line.trim();
  const withoutOuterPipes = trimmed
    .replace(/^\|/, "")
    .replace(/\|$/, "");
  return withoutOuterPipes.split("|").map((c) => c.trim());
}

function isTableSeparatorLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("|") || !trimmed.includes("-")) return false;
  const cells = parseTableCells(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

/**
 * Componente Canônico de Formatação Markdown (<MarkdownRenderer />) do SoftForge.
 * Segue estritamente o DESIGN.md: tipografia responsiva (--sf-font-scale), tokens semânticos,
 * quebra natural de linha (whitespace-pre-wrap break-words) sem scroll artificial e zero XSS.
 */
export const MarkdownRenderer: React.FC<MarkdownRendererProps> = ({
  content,
  variant = "default",
  size = "base",
  className,
}) => {
  const inverted = variant === "inverted";

  const blocks = React.useMemo(() => {
    if (!content) return [];

    const normalized = content.replace(/\r\n/g, "\n");
    const lines = normalized.split("\n");
    const elements: React.ReactNode[] = [];

    let i = 0;
    let blockKey = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      // 1. Linha em branco
      if (!trimmed) {
        i++;
        continue;
      }

      // 2. Bloco de código cercado (```lang ... ```)
      if (trimmed.startsWith("```")) {
        const lang = trimmed.slice(3).trim();
        const codeLines: string[] = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i++;
        }
        if (i < lines.length) i++; // Consome o ``` de fechamento
        elements.push(
          <CodeBlock
            key={`code-${blockKey++}`}
            language={lang}
            code={codeLines.join("\n")}
            inverted={inverted}
          />
        );
        continue;
      }

      // 3. Divisor horizontal (---, ***, ___)
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
        elements.push(
          <hr
            key={`hr-${blockKey++}`}
            className={cn(
              "my-3",
              inverted ? "border-primary-foreground/25" : "border-border"
            )}
          />
        );
        i++;
        continue;
      }

      // 4. Cabeçalhos Markdown (# H1 .. ###### H6)
      const headingMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
      if (headingMatch) {
        const level = headingMatch[1].length;
        const headingText = headingMatch[2];
        const k = `h-${blockKey++}`;
        const hChildren = parseInlineMarkdown(headingText, inverted, k);

        const levelClasses: Record<number, string> = {
          1: "text-base sm:text-lg font-bold tracking-tight mt-3 mb-1",
          2: "text-sm sm:text-base font-bold tracking-tight mt-2.5 mb-1",
          3: "text-xs sm:text-sm font-bold mt-2 mb-0.5",
          4: "text-xs font-bold uppercase tracking-wider mt-2 mb-0.5",
          5: "text-xs font-semibold mt-1.5 mb-0.5",
          6: "text-xs font-semibold text-muted-foreground mt-1.5 mb-0.5",
        };

        elements.push(
          <div
            key={k}
            className={cn(
              levelClasses[level] || levelClasses[3],
              inverted ? "text-primary-foreground" : "text-foreground"
            )}
          >
            {hChildren}
          </div>
        );
        i++;
        continue;
      }

      // 5. Tabela GFM (linha com | seguida de linha separadora | --- | --- |)
      if (
        trimmed.includes("|") &&
        i + 1 < lines.length &&
        isTableSeparatorLine(lines[i + 1])
      ) {
        const headerCells = parseTableCells(lines[i]);
        i += 2; // Pula cabeçalho e linha separadora
        const bodyRows: string[][] = [];
        while (
          i < lines.length &&
          lines[i].trim().includes("|") &&
          lines[i].trim() !== ""
        ) {
          bodyRows.push(parseTableCells(lines[i]));
          i++;
        }

        const k = `tbl-${blockKey++}`;
        elements.push(
          <div
            key={k}
            className="my-2.5 overflow-x-auto rounded-lg border border-border bg-card"
          >
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/60 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  {headerCells.map((cell, cIdx) => (
                    <th key={`${k}-th-${cIdx}`} className="py-2 px-3">
                      {parseInlineMarkdown(cell, false, `${k}-th-${cIdx}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border/70">
                {bodyRows.map((row, rIdx) => (
                  <tr
                    key={`${k}-tr-${rIdx}`}
                    className={rIdx % 2 === 1 ? "bg-muted/20" : ""}
                  >
                    {headerCells.map((_, cIdx) => (
                      <td
                        key={`${k}-td-${rIdx}-${cIdx}`}
                        className="py-2 px-3 text-foreground align-top"
                      >
                        {parseInlineMarkdown(
                          row[cIdx] || "",
                          false,
                          `${k}-td-${rIdx}-${cIdx}`
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
        continue;
      }

      // 6. Citação / Blockquote (> ...)
      if (trimmed.startsWith(">")) {
        const quoteLines: string[] = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i++;
        }
        const k = `bq-${blockKey++}`;
        elements.push(
          <blockquote
            key={k}
            className={cn(
              "my-2 border-l-2 pl-3 py-1 text-[0.95em] italic rounded-r-md space-y-1",
              inverted
                ? "border-primary-foreground/60 bg-white/10 text-primary-foreground/90"
                : "border-primary bg-primary/5 text-muted-foreground"
            )}
          >
            {quoteLines.map((ql, qIdx) => (
              <p key={`${k}-${qIdx}`}>
                {parseInlineMarkdown(ql, inverted, `${k}-${qIdx}`)}
              </p>
            ))}
          </blockquote>
        );
        continue;
      }

      // 7. Lista Não-Ordenada (- item, * item, + item) e Task List (- [ ] / - [x])
      if (/^[-*+]\s+/.test(trimmed)) {
        const items: { text: string; checked?: boolean; indent: number }[] = [];
        while (i < lines.length) {
          const rawLine = lines[i];
          const matchUl = /^(\s*)[-*+]\s+(.+)$/.exec(rawLine);
          if (!matchUl) break;
          const indent = Math.min(2, Math.floor(matchUl[1].length / 2));
          let itemContent = matchUl[2];
          let checked: boolean | undefined = undefined;

          const taskMatch = /^\[([ xX])\]\s+(.+)$/.exec(itemContent);
          if (taskMatch) {
            checked = taskMatch[1].toLowerCase() === "x";
            itemContent = taskMatch[2];
          }

          items.push({ text: itemContent, checked, indent });
          i++;
        }

        const k = `ul-${blockKey++}`;
        elements.push(
          <ul key={k} className="my-1.5 space-y-1.5">
            {items.map((item, idx) => (
              <li
                key={`${k}-${idx}`}
                className={cn(
                  "flex items-start gap-2 leading-relaxed",
                  item.indent === 1 && "ml-4",
                  item.indent === 2 && "ml-8"
                )}
              >
                {item.checked !== undefined ? (
                  item.checked ? (
                    <IconSquareCheckFilled
                      size={15}
                      className={cn(
                        "mt-0.5 shrink-0",
                        inverted ? "text-primary-foreground" : "text-primary"
                      )}
                    />
                  ) : (
                    <IconSquare
                      size={15}
                      className="mt-0.5 shrink-0 opacity-60"
                    />
                  )
                ) : (
                  <span
                    className={cn(
                      "mt-2 h-1.5 w-1.5 rounded-full shrink-0",
                      inverted ? "bg-primary-foreground/80" : "bg-primary"
                    )}
                  />
                )}
                <span className="min-w-0 flex-1 break-words">
                  {parseInlineMarkdown(item.text, inverted, `${k}-li-${idx}`)}
                </span>
              </li>
            ))}
          </ul>
        );
        continue;
      }

      // 8. Lista Ordenada (1. item, 2. item)
      if (/^\d+\.\s+/.test(trimmed)) {
        const items: { num: string; text: string }[] = [];
        while (i < lines.length) {
          const matchOl = /^\s*(\d+)\.\s+(.+)$/.exec(lines[i]);
          if (!matchOl) break;
          items.push({ num: matchOl[1], text: matchOl[2] });
          i++;
        }

        const k = `ol-${blockKey++}`;
        elements.push(
          <ol key={k} className="my-1.5 space-y-1.5">
            {items.map((item, idx) => (
              <li
                key={`${k}-${idx}`}
                className="flex items-start gap-2 leading-relaxed"
              >
                <span
                  className={cn(
                    "font-mono text-xs font-bold shrink-0 mt-0.5",
                    inverted ? "text-primary-foreground/90" : "text-primary"
                  )}
                >
                  {item.num}.
                </span>
                <span className="min-w-0 flex-1 break-words">
                  {parseInlineMarkdown(item.text, inverted, `${k}-oli-${idx}`)}
                </span>
              </li>
            ))}
          </ol>
        );
        continue;
      }

      // 9. Parágrafo comum (agrupa linhas consecutivas até encontrar linha vazia ou bloco especial)
      const paraLines: string[] = [];
      while (i < lines.length) {
        const cur = lines[i];
        const curTrim = cur.trim();
        if (
          !curTrim ||
          curTrim.startsWith("```") ||
          curTrim.startsWith(">") ||
          /^(#{1,6})\s+/.test(curTrim) ||
          /^(-{3,}|\*{3,}|_{3,})$/.test(curTrim) ||
          /^[-*+]\s+/.test(curTrim) ||
          /^\d+\.\s+/.test(curTrim) ||
          (curTrim.includes("|") &&
            i + 1 < lines.length &&
            isTableSeparatorLine(lines[i + 1]))
        ) {
          break;
        }
        paraLines.push(cur);
        i++;
      }

      const k = `p-${blockKey++}`;
      elements.push(
        <p key={k} className="leading-relaxed break-words">
          {paraLines.map((pl, pIdx) => (
            <React.Fragment key={`${k}-l-${pIdx}`}>
              {pIdx > 0 && <br />}
              {parseInlineMarkdown(pl, inverted, `${k}-l-${pIdx}`)}
            </React.Fragment>
          ))}
        </p>
      );
    }

    return elements;
  }, [content, inverted]);

  return (
    <div
      className={cn(
        "space-y-2 break-words",
        size === "sm"
          ? "text-[length:var(--sf-chat-font-size,0.75rem)]"
          : "text-[length:var(--sf-chat-font-size,0.875rem)]",
        inverted ? "text-primary-foreground" : "text-foreground",
        className
      )}
    >
      {blocks}
    </div>
  );
};
