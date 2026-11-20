import React from "react";
import {
  IconExternalLink,
  IconSquare,
  IconSquareCheckFilled,
} from "@tabler/icons-react";
import {
  ChatContactCard,
  type ChatContactDirectory,
  type DetectedMessageContact,
  type ResolvedMessageContact,
  resolveContactInDirectory,
  segmentMessageForContactCards,
} from "@/features/conversa_inbox/components/chatContactCards";
import {
  type GroupMentionParticipant,
  renderTextWithGroupMentions,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { cn } from "@/lib/utils";

export interface ChatBodyContactCardsConfig {
  workspaceId?: string;
  directory: ChatContactDirectory;
  onOpenConversation?: (resolved: ResolvedMessageContact) => void;
  onInsertContact?: (contact: DetectedMessageContact) => void;
}

export interface ChatFormattedBodyProps {
  text: string;
  isOutbound?: boolean;
  participants?: GroupMentionParticipant[];
  contactCards?: ChatBodyContactCardsConfig;
  className?: string;
}

function isSafeChatUrl(url: string): boolean {
  const trimmed = url.trim().toLowerCase();
  return (
    trimmed.startsWith("http://") ||
    trimmed.startsWith("https://") ||
    trimmed.startsWith("mailto:") ||
    trimmed.startsWith("/")
  );
}

const LEFT_BOUNDARY_RE = /[\s([{"'.,:;!?¡¿\-/*_~>]/;
const RIGHT_BOUNDARY_RE = /[\s)\]}'".,:;!?¡¿\-/*_~<]/;

function isValidLeftBoundary(text: string, index: number): boolean {
  if (index <= 0) return true;
  return LEFT_BOUNDARY_RE.test(text[index - 1]);
}

function isValidRightBoundary(text: string, afterIndex: number): boolean {
  if (afterIndex >= text.length) return true;
  return RIGHT_BOUNDARY_RE.test(text[afterIndex]);
}

interface InlineFormatRule {
  open: string;
  close: string;
  kind: "boldItalic" | "bold" | "italic" | "strike";
  requireBoundary: boolean;
}

const INLINE_FORMAT_RULES: InlineFormatRule[] = [
  { open: "***", close: "***", kind: "boldItalic", requireBoundary: false },
  { open: "___", close: "___", kind: "boldItalic", requireBoundary: true },
  { open: "*_", close: "_*", kind: "boldItalic", requireBoundary: true },
  { open: "_*", close: "*_", kind: "boldItalic", requireBoundary: true },
  { open: "**", close: "**", kind: "bold", requireBoundary: false },
  { open: "__", close: "__", kind: "bold", requireBoundary: true },
  { open: "~~", close: "~~", kind: "strike", requireBoundary: false },
  { open: "*", close: "*", kind: "bold", requireBoundary: true },
  { open: "_", close: "_", kind: "italic", requireBoundary: true },
  { open: "~", close: "~", kind: "strike", requireBoundary: true },
];

function findClosingInlineToken(
  text: string,
  startSearch: number,
  rule: InlineFormatRule
): number {
  const closeLen = rule.close.length;
  let pos = startSearch;
  while (pos <= text.length - closeLen) {
    const idx = text.indexOf(rule.close, pos);
    if (idx < 0) return -1;
    if (idx > startSearch) {
      const charBefore = text[idx - 1];
      if (!/\s/.test(charBefore)) {
        const afterClose = idx + closeLen;
        const singleStarMismatch =
          rule.open === "*" &&
          (text[idx - 1] === "*" || text[afterClose] === "*");
        const singleUnderMismatch =
          rule.open === "_" &&
          (text[idx - 1] === "_" || text[afterClose] === "_");
        const singleTildeMismatch =
          rule.open === "~" &&
          (text[idx - 1] === "~" || text[afterClose] === "~");

        if (
          !singleStarMismatch &&
          !singleUnderMismatch &&
          !singleTildeMismatch &&
          (!rule.requireBoundary || isValidRightBoundary(text, afterClose))
        ) {
          return idx;
        }
      }
    }
    pos = idx + 1;
  }
  return -1;
}

function renderPlainLeaf(
  chunk: string,
  participants: GroupMentionParticipant[] | undefined,
  isOutbound: boolean,
  key: string
): React.ReactNode {
  if (!chunk) return null;
  if (participants && participants.length > 0) {
    return (
      <React.Fragment key={key}>
        {renderTextWithGroupMentions(chunk, participants, isOutbound)}
      </React.Fragment>
    );
  }
  return chunk;
}

function trimBareUrlTrailingPunctuation(rawUrl: string): string {
  let cleaned = rawUrl;
  while (cleaned.length > 0) {
    const last = cleaned[cleaned.length - 1];
    if (last === "." || last === "," || last === ";" || last === ":" || last === "!" || last === "?") {
      cleaned = cleaned.slice(0, -1);
      continue;
    }
    if (last === ")") {
      const opens = (cleaned.match(/\(/g) || []).length;
      const closes = (cleaned.match(/\)/g) || []).length;
      if (closes > opens) {
        cleaned = cleaned.slice(0, -1);
        continue;
      }
    }
    break;
  }
  return cleaned;
}

function parseInlineChatFormatting(
  text: string,
  isOutbound: boolean,
  participants: GroupMentionParticipant[] | undefined,
  keyPrefix: string
): React.ReactNode[] {
  if (!text) return [];
  const nodes: React.ReactNode[] = [];
  let plainBuf = "";
  let idx = 0;
  let i = 0;

  const flushPlain = () => {
    if (!plainBuf) return;
    nodes.push(renderPlainLeaf(plainBuf, participants, isOutbound, `${keyPrefix}-txt-${idx++}`));
    plainBuf = "";
  };

  while (i < text.length) {
    // 1. Monoespaçado inline com 3 crases (padrão WhatsApp ```código```)
    if (text.startsWith("```", i)) {
      const closeIdx = text.indexOf("```", i + 3);
      if (closeIdx > i + 3) {
        flushPlain();
        const codeText = text.slice(i + 3, closeIdx);
        nodes.push(
          <code
            key={`${keyPrefix}-mono3-${idx++}`}
            className={cn(
              "px-1.5 py-0.5 rounded font-mono text-[0.9em] break-words",
              isOutbound
                ? "bg-primary-foreground/20 text-primary-foreground"
                : "bg-muted border border-border/80 text-foreground"
            )}
          >
            {codeText}
          </code>
        );
        i = closeIdx + 3;
        continue;
      }
    }

    // 2. Código inline com 1 crase (`código`)
    if (text[i] === "`") {
      const closeIdx = text.indexOf("`", i + 1);
      if (closeIdx > i + 1) {
        flushPlain();
        const codeText = text.slice(i + 1, closeIdx);
        nodes.push(
          <code
            key={`${keyPrefix}-mono1-${idx++}`}
            className={cn(
              "px-1 py-0.5 rounded font-mono text-[0.9em] break-words",
              isOutbound
                ? "bg-primary-foreground/20 text-primary-foreground"
                : "bg-muted border border-border/80 text-foreground"
            )}
          >
            {codeText}
          </code>
        );
        i = closeIdx + 1;
        continue;
      }
    }

    // 3. Link Markdown [rótulo](url)
    if (text[i] === "[") {
      const linkMatch = /^\[([^\]\n]+)\]\(([^)\s]+)\)/.exec(text.slice(i));
      if (linkMatch && isSafeChatUrl(linkMatch[2])) {
        flushPlain();
        const label = linkMatch[1];
        const href = linkMatch[2];
        const isExternal = href.startsWith("http://") || href.startsWith("https://");
        const k = `${keyPrefix}-mdlink-${idx++}`;
        nodes.push(
          <a
            key={k}
            href={href}
            target={isExternal ? "_blank" : undefined}
            rel={isExternal ? "noopener noreferrer" : undefined}
            className={cn(
              "inline-flex items-center gap-0.5 underline underline-offset-2 font-medium transition-opacity hover:opacity-80 break-all",
              isOutbound ? "text-primary-foreground" : "text-primary"
            )}
          >
            <span>{parseInlineChatFormatting(label, isOutbound, participants, `${k}-lbl`)}</span>
            {isExternal ? <IconExternalLink size={11} className="shrink-0" /> : null}
          </a>
        );
        i += linkMatch[0].length;
        continue;
      }
    }

    // 4. Auto-link para URLs puras http:// ou https:// (antes de _ / ~ / *)
    if (
      (text.startsWith("https://", i) || text.startsWith("http://", i)) &&
      isValidLeftBoundary(text, i)
    ) {
      const urlMatch = /^https?:\/\/[^\s<>]+/.exec(text.slice(i));
      if (urlMatch) {
        const cleanUrl = trimBareUrlTrailingPunctuation(urlMatch[0]);
        if (cleanUrl.length > 8) {
          flushPlain();
          nodes.push(
            <a
              key={`${keyPrefix}-url-${idx++}`}
              href={cleanUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={cn(
                "underline underline-offset-2 font-medium transition-opacity hover:opacity-80 break-all",
                isOutbound ? "text-primary-foreground" : "text-primary"
              )}
            >
              {cleanUrl}
            </a>
          );
          i += cleanUrl.length;
          continue;
        }
      }
    }

    // 5. Formatações inline WhatsApp + Markdown
    let matchedRule = false;
    for (const rule of INLINE_FORMAT_RULES) {
      if (!text.startsWith(rule.open, i)) continue;
      if (rule.requireBoundary && !isValidLeftBoundary(text, i)) continue;
      const contentStart = i + rule.open.length;
      if (contentStart >= text.length || /\s/.test(text[contentStart])) continue;

      if (rule.open === "*" && text.startsWith("**", i)) continue;
      if (rule.open === "_" && text.startsWith("__", i)) continue;
      if (rule.open === "~" && text.startsWith("~~", i)) continue;

      const closeIdx = findClosingInlineToken(text, contentStart, rule);
      if (closeIdx > contentStart) {
        flushPlain();
        const innerText = text.slice(contentStart, closeIdx);
        const k = `${keyPrefix}-${rule.kind}-${idx++}`;
        const children = parseInlineChatFormatting(innerText, isOutbound, participants, k);

        if (rule.kind === "boldItalic") {
          nodes.push(
            <strong key={k} className="font-bold italic">
              {children}
            </strong>
          );
        } else if (rule.kind === "bold") {
          nodes.push(
            <strong key={k} className="font-semibold">
              {children}
            </strong>
          );
        } else if (rule.kind === "italic") {
          nodes.push(
            <em key={k} className="italic">
              {children}
            </em>
          );
        } else {
          nodes.push(
            <del key={k} className="line-through opacity-80">
              {children}
            </del>
          );
        }
        i = closeIdx + rule.close.length;
        matchedRule = true;
        break;
      }
    }
    if (matchedRule) continue;

    plainBuf += text[i];
    i += 1;
  }

  flushPlain();
  return nodes;
}

function parseTableCells(line: string): string[] {
  const trimmed = line.trim();
  const withoutOuterPipes = trimmed.replace(/^\|/, "").replace(/\|$/, "");
  return withoutOuterPipes.split("|").map((c) => c.trim());
}

function isTableSeparatorLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("|") || !trimmed.includes("-")) return false;
  const cells = parseTableCells(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

function hasMultilineFenceClosure(lines: string[], startIndex: number): boolean {
  for (let j = startIndex + 1; j < lines.length; j++) {
    if (lines[j].trim().startsWith("```")) {
      return true;
    }
  }
  return false;
}

function renderFormattedBlocks(
  text: string,
  isOutbound: boolean,
  participants: GroupMentionParticipant[] | undefined,
  keySeed: string
): React.ReactNode[] {
  if (!text) return [];
  const normalized = text.replace(/\r\n/g, "\n");
  const lines = normalized.split("\n");
  const elements: React.ReactNode[] = [];
  let i = 0;
  let blockKey = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // 1. Bloco de código cercado multilinha (```lang\n...\n```)
    const isFenceStart =
      trimmed.startsWith("```") &&
      !(trimmed.length > 3 && trimmed.slice(3).includes("```")) &&
      hasMultilineFenceClosure(lines, i);

    if (isFenceStart) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      elements.push(
        <div
          key={`${keySeed}-cblk-${blockKey++}`}
          className={cn(
            "my-1.5 rounded-lg border overflow-hidden text-xs font-mono",
            isOutbound
              ? "border-primary-foreground/25 bg-black/20 text-primary-foreground"
              : "border-border bg-muted/50 text-foreground"
          )}
        >
          {lang ? (
            <div
              className={cn(
                "px-2.5 py-1 border-b text-[10px] uppercase tracking-wider font-semibold",
                isOutbound
                  ? "border-primary-foreground/20 bg-black/15 text-primary-foreground/80"
                  : "border-border bg-card/60 text-muted-foreground"
              )}
            >
              {lang}
            </div>
          ) : null}
          <pre className="p-2.5 whitespace-pre-wrap break-words leading-relaxed text-[12px]">
            <code>{codeLines.join("\n")}</code>
          </pre>
        </div>
      );
      continue;
    }

    // 2. Divisor horizontal (---, ***, ___)
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      elements.push(
        <hr
          key={`${keySeed}-hr-${blockKey++}`}
          className={cn(
            "my-1.5",
            isOutbound ? "border-primary-foreground/30" : "border-border"
          )}
        />
      );
      i += 1;
      continue;
    }

    // 3. Cabeçalhos Markdown (# H1 .. ###### H6)
    const headingMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const k = `${keySeed}-h-${blockKey++}`;
      const levelClass =
        level === 1
          ? "text-sm font-bold tracking-tight"
          : level === 2
            ? "text-[13.5px] font-bold tracking-tight"
            : "text-[13px] font-bold";
      elements.push(
        <div key={k} className={cn("leading-snug break-words", levelClass)}>
          {parseInlineChatFormatting(headingMatch[2], isOutbound, participants, k)}
        </div>
      );
      i += 1;
      continue;
    }

    // 4. Tabela GFM
    if (
      trimmed.includes("|") &&
      i + 1 < lines.length &&
      isTableSeparatorLine(lines[i + 1])
    ) {
      const headerCells = parseTableCells(lines[i]);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
        bodyRows.push(parseTableCells(lines[i]));
        i += 1;
      }
      const k = `${keySeed}-tbl-${blockKey++}`;
      elements.push(
        <div
          key={k}
          className={cn(
            "my-1.5 overflow-x-auto rounded-lg border",
            isOutbound
              ? "border-primary-foreground/25 bg-black/15"
              : "border-border bg-background"
          )}
        >
          <table className="w-full text-left border-collapse text-[11px]">
            <thead>
              <tr
                className={cn(
                  "border-b font-bold",
                  isOutbound
                    ? "border-primary-foreground/20 bg-black/15"
                    : "border-border bg-muted/50 text-muted-foreground"
                )}
              >
                {headerCells.map((cell, cIdx) => (
                  <th key={`${k}-th-${cIdx}`} className="py-1.5 px-2.5">
                    {parseInlineChatFormatting(
                      cell,
                      isOutbound,
                      participants,
                      `${k}-th-${cIdx}`
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody
              className={cn(
                "divide-y",
                isOutbound ? "divide-primary-foreground/15" : "divide-border/70"
              )}
            >
              {bodyRows.map((row, rIdx) => (
                <tr key={`${k}-tr-${rIdx}`}>
                  {headerCells.map((_, cIdx) => (
                    <td key={`${k}-td-${rIdx}-${cIdx}`} className="py-1.5 px-2.5 align-top">
                      {parseInlineChatFormatting(
                        row[cIdx] || "",
                        isOutbound,
                        participants,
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

    // 5. Citação / Blockquote (> texto)
    if (/^>(\s|$)/.test(trimmed)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^>(\s|$)/.test(lines[i].trim())) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      const k = `${keySeed}-bq-${blockKey++}`;
      elements.push(
        <blockquote
          key={k}
          className={cn(
            "my-1 border-l-2 pl-2.5 py-0.5 rounded-r text-[12.5px] leading-relaxed",
            isOutbound
              ? "border-primary-foreground/70 bg-primary-foreground/10 text-primary-foreground/95"
              : "border-primary bg-muted/60 text-foreground/90"
          )}
        >
          {quoteLines.map((ql, qIdx) => (
            <React.Fragment key={`${k}-${qIdx}`}>
              {qIdx > 0 && <br />}
              {parseInlineChatFormatting(ql, isOutbound, participants, `${k}-${qIdx}`)}
            </React.Fragment>
          ))}
        </blockquote>
      );
      continue;
    }

    // 6. Lista Não-Ordenada (- item, * item, + item, - [ ] / - [x])
    if (/^[-*+]\s+/.test(trimmed)) {
      const items: { text: string; checked?: boolean; indent: number }[] = [];
      while (i < lines.length) {
        const matchUl = /^(\s*)[-*+]\s+(.+)$/.exec(lines[i]);
        if (!matchUl) break;
        const indent = Math.min(2, Math.floor(matchUl[1].length / 2));
        let itemContent = matchUl[2];
        let checked: boolean | undefined;
        const taskMatch = /^\[([ xX])\]\s+(.+)$/.exec(itemContent);
        if (taskMatch) {
          checked = taskMatch[1].toLowerCase() === "x";
          itemContent = taskMatch[2];
        }
        items.push({ text: itemContent, checked, indent });
        i += 1;
      }
      const k = `${keySeed}-ul-${blockKey++}`;
      elements.push(
        <ul key={k} className="my-0.5 space-y-0.5">
          {items.map((item, idx) => (
            <li
              key={`${k}-${idx}`}
              className={cn(
                "flex items-start gap-2 leading-relaxed",
                item.indent === 1 && "ml-3.5",
                item.indent === 2 && "ml-7"
              )}
            >
              {item.checked !== undefined ? (
                item.checked ? (
                  <IconSquareCheckFilled
                    size={14}
                    className={cn(
                      "mt-0.5 shrink-0",
                      isOutbound ? "text-primary-foreground" : "text-primary"
                    )}
                  />
                ) : (
                  <IconSquare size={14} className="mt-0.5 shrink-0 opacity-70" />
                )
              ) : (
                <span
                  className={cn(
                    "mt-2 h-1.5 w-1.5 rounded-full shrink-0",
                    isOutbound ? "bg-primary-foreground/85" : "bg-primary"
                  )}
                />
              )}
              <span className="min-w-0 flex-1 break-words">
                {parseInlineChatFormatting(
                  item.text,
                  isOutbound,
                  participants,
                  `${k}-li-${idx}`
                )}
              </span>
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // 7. Lista Ordenada (1. item, 2. item)
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: { num: string; text: string }[] = [];
      while (i < lines.length) {
        const matchOl = /^\s*(\d+)\.\s+(.+)$/.exec(lines[i]);
        if (!matchOl) break;
        items.push({ num: matchOl[1], text: matchOl[2] });
        i += 1;
      }
      const k = `${keySeed}-ol-${blockKey++}`;
      elements.push(
        <ol key={k} className="my-0.5 space-y-0.5">
          {items.map((item, idx) => (
            <li key={`${k}-${idx}`} className="flex items-start gap-1.5 leading-relaxed">
              <span
                className={cn(
                  "font-mono text-[11px] font-bold shrink-0 mt-0.5",
                  isOutbound ? "text-primary-foreground/90" : "text-primary"
                )}
              >
                {item.num}.
              </span>
              <span className="min-w-0 flex-1 break-words">
                {parseInlineChatFormatting(
                  item.text,
                  isOutbound,
                  participants,
                  `${k}-oli-${idx}`
                )}
              </span>
            </li>
          ))}
        </ol>
      );
      continue;
    }

    // 8. Parágrafo comum preservando quebras de linha individuais
    const paraLines: string[] = [];
    while (i < lines.length) {
      const cur = lines[i];
      const curTrim = cur.trim();
      if (
        !curTrim ||
        (curTrim.startsWith("```") &&
          !(curTrim.length > 3 && curTrim.slice(3).includes("```")) &&
          hasMultilineFenceClosure(lines, i)) ||
        /^>(\s|$)/.test(curTrim) ||
        /^(#{1,6})\s+/.test(curTrim) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(curTrim) ||
        /^[-*+]\s+/.test(curTrim) ||
        /^\d+\.\s+/.test(curTrim) ||
        (curTrim.includes("|") && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(cur);
      i += 1;
    }

    const k = `${keySeed}-p-${blockKey++}`;
    elements.push(
      <p key={k} className="leading-relaxed break-words">
        {paraLines.map((pl, pIdx) => (
          <React.Fragment key={`${k}-l-${pIdx}`}>
            {pIdx > 0 && <br />}
            {parseInlineChatFormatting(pl, isOutbound, participants, `${k}-l-${pIdx}`)}
          </React.Fragment>
        ))}
      </p>
    );
  }

  return elements;
}

/**
 * Renderizador seguro e unificado de texto em mensagens de chat (`/crm/inbox`, `/crm/grupos`, histórico e auditoria).
 * Reconhece simultaneamente formatação nativa do WhatsApp (`*negrito*`, `_itálico_`, `~riscado~`, `` ```mono``` ``, `> citação`, listas `- ` / `* ` / `1. `)
 * e Markdown GFM (`**negrito**`, `~~riscado~~`, `` `código` ``, `# títulos`, `[links](url)`, URLs clicáveis, blocos ` ``` `, tabelas),
 * preservando quebras de linha, chips `@Nome` de menções em grupos e Cartões Visuais de Contato quando `contactCards` está ativo.
 */
export const ChatFormattedBody: React.FC<ChatFormattedBodyProps> = ({
  text,
  isOutbound = false,
  participants,
  contactCards,
  className,
}) => {
  const contentNodes = React.useMemo(() => {
    if (!text) return [];
    if (!contactCards) {
      return renderFormattedBlocks(text, isOutbound, participants, "b");
    }

    const segmented = segmentMessageForContactCards(text);
    if (
      segmented.segments.length === 0 &&
      segmented.appendedLooseContacts.length === 0
    ) {
      return renderFormattedBlocks(text, isOutbound, participants, "b");
    }

    const nodes: React.ReactNode[] = [];
    segmented.segments.forEach((seg, segIdx) => {
      if (seg.kind === "text") {
        nodes.push(
          ...renderFormattedBlocks(seg.content, isOutbound, participants, `seg-${segIdx}`)
        );
      } else {
        const resolved = resolveContactInDirectory(seg.contact, contactCards.directory);
        nodes.push(
          <ChatContactCard
            key={`stamp-card-${segIdx}-${seg.contact.phoneKey}`}
            workspaceId={contactCards.workspaceId}
            resolved={resolved}
            isOutbound={isOutbound}
            onOpenConversation={contactCards.onOpenConversation}
            onInsertContact={contactCards.onInsertContact}
          />
        );
      }
    });

    if (segmented.appendedLooseContacts.length > 0) {
      nodes.push(
        <div key="loose-contact-cards" className="space-y-1.5 pt-1">
          {segmented.appendedLooseContacts.map((looseContact) => {
            const resolved = resolveContactInDirectory(
              looseContact,
              contactCards.directory
            );
            return (
              <ChatContactCard
                key={`loose-card-${looseContact.phoneKey}`}
                workspaceId={contactCards.workspaceId}
                resolved={resolved}
                isOutbound={isOutbound}
                onOpenConversation={contactCards.onOpenConversation}
                onInsertContact={contactCards.onInsertContact}
              />
            );
          })}
        </div>
      );
    }

    return nodes;
  }, [text, isOutbound, participants, contactCards]);

  return (
    <div className={cn("space-y-1.5 text-[13px] break-words", className)}>
      {contentNodes}
    </div>
  );
};
