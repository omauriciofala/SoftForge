import React, { useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCopy,
  IconExternalLink,
  IconInfoCircle,
  IconSparkles,
  IconSquare,
  IconSquareCheckFilled,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { sanitizeSafeHref, sanitizeSafeImageSrc } from "@/lib/url-safety";

export interface DocsMarkdownContentProps {
  content: string;
  onNavigateLink?: (href: string) => void;
  className?: string;
}

export function slugifyHeading(raw: string): string {
  return (raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "") || "secao";
}

const CALLOUT_STYLES: Record<
  string,
  { label: string; border: string; bg: string; icon: React.ReactNode }
> = {
  NOTE: {
    label: "Nota",
    border: "border-primary/40",
    bg: "bg-primary/5",
    icon: <IconInfoCircle size={15} className="text-primary shrink-0 mt-0.5" />,
  },
  TIP: {
    label: "Dica",
    border: "border-emerald-500/40",
    bg: "bg-emerald-500/5",
    icon: <IconSparkles size={15} className="text-emerald-600 shrink-0 mt-0.5" />,
  },
  IMPORTANT: {
    label: "Importante",
    border: "border-amber-500/40",
    bg: "bg-amber-500/5",
    icon: <IconInfoCircle size={15} className="text-amber-600 shrink-0 mt-0.5" />,
  },
  WARNING: {
    label: "Atenção",
    border: "border-amber-500/50",
    bg: "bg-amber-500/10",
    icon: <IconAlertTriangle size={15} className="text-amber-600 shrink-0 mt-0.5" />,
  },
  CAUTION: {
    label: "Cuidado",
    border: "border-destructive/50",
    bg: "bg-destructive/10",
    icon: <IconAlertTriangle size={15} className="text-destructive shrink-0 mt-0.5" />,
  },
};

const CodeBlockBox: React.FC<{ language: string; code: string }> = ({ language, code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="my-4 rounded-lg border border-border bg-muted/40 overflow-hidden">
      <div className="px-3.5 py-1.5 border-b border-border bg-card flex items-center justify-between gap-2 text-[11px] font-mono text-muted-foreground">
        <span className="uppercase tracking-wider font-semibold">{language || "código"}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-sans font-medium text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
        >
          {copied ? (
            <>
              <IconCheck size={12} className="text-primary" />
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
      <pre className="p-3.5 text-xs font-mono leading-relaxed overflow-x-auto text-foreground">
        <code>{code}</code>
      </pre>
    </div>
  );
};

function renderInlineTokens(
  text: string,
  keyPrefix: string,
  onNavigateLink?: (href: string) => void
): React.ReactNode[] {
  const regex =
    /(!\[[^\]]*\]\([^)]+\)|`[^`]+`|\*\*[^*]+\*\*|~~[^~]+~~|\*[^*\n]+\*|\[[^\]]+\]\([^)]+\))/g;
  const parts = text.split(regex);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    const imgMatch = part.match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
    if (imgMatch) {
      const [, alt, src] = imgMatch;
      const safeSrc = sanitizeSafeImageSrc(src);
      if (!safeSrc) {
        return <span key={key}>{alt || ""}</span>;
      }
      return (
        <img
          key={key}
          src={safeSrc}
          alt={alt || "Imagem da documentação"}
          loading="lazy"
          className="my-3 max-w-full rounded-lg border border-border bg-card shadow-2xs"
        />
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 3) {
      return (
        <code
          key={key}
          className="rounded border border-border/60 bg-muted px-1.5 py-0.5 font-mono text-[0.85em] font-medium text-foreground"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**") && part.length >= 5) {
      return (
        <strong key={key} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("~~") && part.endsWith("~~") && part.length >= 5) {
      return (
        <del key={key} className="line-through text-muted-foreground">
          {part.slice(2, -2)}
        </del>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length >= 3) {
      return (
        <em key={key} className="italic">
          {part.slice(1, -1)}
        </em>
      );
    }
    const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (linkMatch) {
      const [, label, href] = linkMatch;
      const safeHref = sanitizeSafeHref(href);
      if (!safeHref) {
        return <span key={key}>{label}</span>;
      }
      const isExternal = /^https?:\/\//i.test(safeHref);
      return (
        <a
          key={key}
          href={safeHref}
          target={isExternal ? "_blank" : undefined}
          rel={isExternal ? "noreferrer" : undefined}
          onClick={(e) => {
            if (!isExternal && onNavigateLink) {
              e.preventDefault();
              onNavigateLink(safeHref);
            }
          }}
          className="inline-flex items-center gap-0.5 font-medium text-primary underline underline-offset-4 hover:text-primary/80"
        >
          <span>{label}</span>
          {isExternal && <IconExternalLink size={12} />}
        </a>
      );
    }
    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

function isTableDivider(line: string): boolean {
  const clean = line.trim();
  return clean.includes("|") && /^\|?[\s:|-]+\|?$/.test(clean) && clean.includes("-");
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((c) => c.trim());
}

export const DocsMarkdownContent: React.FC<DocsMarkdownContentProps> = ({
  content,
  onNavigateLink,
  className,
}) => {
  const lines = (content || "").replace(/\r\n/g, "\n").split("\n");
  const nodes: React.ReactNode[] = [];
  const anchorCounter: Record<string, number> = {};

  const nextAnchor = (rawTitle: string): string => {
    const base = slugifyHeading(rawTitle.replace(/`([^`]+)`/g, "$1"));
    const count = anchorCounter[base] ?? 0;
    anchorCounter[base] = count + 1;
    return count === 0 ? base : `${base}-${count}`;
  };

  let i = 0;
  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    if (trimmed.startsWith("```") || trimmed.startsWith("~~~")) {
      const fence = trimmed.startsWith("```") ? "```" : "~~~";
      const lang = trimmed.slice(fence.length).trim();
      const buf: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(fence)) {
        buf.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      nodes.push(<CodeBlockBox key={`code-${i}`} language={lang} code={buf.join("\n")} />);
      continue;
    }

    if (/^([-*_])\1{2,}$/.test(trimmed)) {
      nodes.push(<hr key={`hr-${i}`} className="my-6 border-border" />);
      i += 1;
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+?)\s*#*$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const text = headingMatch[2];
      const anchor = nextAnchor(text);
      if (level === 1) {
        nodes.push(
          <h1 key={`h1-${i}`} id={anchor} className="scroll-mt-20 mt-6 mb-3 text-2xl font-bold tracking-tight text-foreground">
            {renderInlineTokens(text, `h1-${i}`, onNavigateLink)}
          </h1>
        );
      } else if (level === 2) {
        nodes.push(
          <h2 key={`h2-${i}`} id={anchor} className="scroll-mt-20 mt-8 mb-3 pb-2 border-b border-border text-xl font-bold tracking-tight text-foreground">
            {renderInlineTokens(text, `h2-${i}`, onNavigateLink)}
          </h2>
        );
      } else if (level === 3) {
        nodes.push(
          <h3 key={`h3-${i}`} id={anchor} className="scroll-mt-20 mt-6 mb-2 text-base font-bold text-foreground">
            {renderInlineTokens(text, `h3-${i}`, onNavigateLink)}
          </h3>
        );
      } else {
        nodes.push(
          <h4 key={`h4-${i}`} id={anchor} className="scroll-mt-20 mt-4 mb-2 text-sm font-semibold text-foreground">
            {renderInlineTokens(text, `h4-${i}`, onNavigateLink)}
          </h4>
        );
      }
      i += 1;
      continue;
    }

    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      const firstLine = quoteLines[0] || "";
      const calloutMatch = firstLine.match(/^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]$/i);
      if (calloutMatch) {
        const meta = CALLOUT_STYLES[calloutMatch[1].toUpperCase()] || CALLOUT_STYLES.NOTE;
        const bodyLines = quoteLines.slice(1).filter(Boolean);
        nodes.push(
          <div key={`callout-${i}`} className={cn("my-4 rounded-lg border p-4 space-y-1.5", meta.border, meta.bg)}>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-foreground">
              {meta.icon}
              <span>{meta.label}</span>
            </div>
            <div className="text-sm leading-relaxed text-foreground/90 space-y-1">
              {bodyLines.map((ln, idx) => (
                <p key={idx}>{renderInlineTokens(ln, `co-${i}-${idx}`, onNavigateLink)}</p>
              ))}
            </div>
          </div>
        );
      } else {
        nodes.push(
          <blockquote
            key={`bq-${i}`}
            className="my-4 border-l-4 border-primary/50 bg-muted/30 pl-4 pr-3 py-2.5 text-sm italic text-muted-foreground rounded-r-md"
          >
            {quoteLines.map((ln, idx) => (
              <p key={idx}>{renderInlineTokens(ln, `bq-${i}-${idx}`, onNavigateLink)}</p>
            ))}
          </blockquote>
        );
      }
      continue;
    }

    if (trimmed.includes("|") && i + 1 < lines.length && isTableDivider(lines[i + 1])) {
      const headers = splitTableRow(lines[i]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }
      nodes.push(
        <div key={`tbl-${i}`} className="my-4 overflow-x-auto rounded-lg border border-border">
          <table className="w-full border-collapse text-left text-xs sm:text-sm">
            <thead className="bg-muted/60 text-foreground">
              <tr>
                {headers.map((cell, cIdx) => (
                  <th key={cIdx} className="border-b border-border px-3 py-2 font-semibold">
                    {renderInlineTokens(cell, `th-${i}-${cIdx}`, onNavigateLink)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border bg-card">
              {rows.map((row, rIdx) => (
                <tr key={rIdx} className="hover:bg-muted/20">
                  {headers.map((_, cIdx) => (
                    <td key={cIdx} className="px-3 py-2 text-foreground/90 align-top">
                      {renderInlineTokens(row[cIdx] || "", `td-${i}-${rIdx}-${cIdx}`, onNavigateLink)}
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

    if (/^[-*+]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*+]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*+]\s+/, ""));
        i += 1;
      }
      nodes.push(
        <ul key={`ul-${i}`} className="my-3 ml-5 list-disc space-y-1.5 text-sm leading-relaxed text-foreground/90">
          {items.map((item, idx) => {
            const taskMatch = item.match(/^\[( |x|X)\]\s+(.*)$/);
            if (taskMatch) {
              const checked = taskMatch[1].toLowerCase() === "x";
              return (
                <li key={idx} className="list-none -ml-5 flex items-start gap-2">
                  {checked ? (
                    <IconSquareCheckFilled size={16} className="text-primary shrink-0 mt-0.5" />
                  ) : (
                    <IconSquare size={16} className="text-muted-foreground shrink-0 mt-0.5" />
                  )}
                  <span>{renderInlineTokens(taskMatch[2], `chk-${i}-${idx}`, onNavigateLink)}</span>
                </li>
              );
            }
            return <li key={idx}>{renderInlineTokens(item, `ul-${i}-${idx}`, onNavigateLink)}</li>;
          })}
        </ul>
      );
      continue;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i += 1;
      }
      nodes.push(
        <ol key={`ol-${i}`} className="my-3 ml-5 list-decimal space-y-1.5 text-sm leading-relaxed text-foreground/90">
          {items.map((item, idx) => (
            <li key={idx}>{renderInlineTokens(item, `ol-${i}-${idx}`, onNavigateLink)}</li>
          ))}
        </ol>
      );
      continue;
    }

    const soloImg = trimmed.match(/^!\[([^\]]*)\]\(([^)]+)\)$/);
    if (soloImg) {
      const safeSoloSrc = sanitizeSafeImageSrc(soloImg[2]);
      if (safeSoloSrc) {
        nodes.push(
          <figure key={`fig-${i}`} className="my-4">
            <img
              src={safeSoloSrc}
              alt={soloImg[1] || "Imagem"}
              loading="lazy"
              className="max-w-full rounded-lg border border-border bg-card shadow-2xs"
            />
            {soloImg[1] && (
              <figcaption className="mt-1.5 text-xs text-muted-foreground">{soloImg[1]}</figcaption>
            )}
          </figure>
        );
      }
      i += 1;
      continue;
    }

    const paraLines: string[] = [trimmed];
    i += 1;
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !lines[i].trim().startsWith("#") &&
      !lines[i].trim().startsWith("```") &&
      !lines[i].trim().startsWith("~~~") &&
      !lines[i].trim().startsWith(">") &&
      !/^[-*+]\s+/.test(lines[i].trim()) &&
      !/^\d+\.\s+/.test(lines[i].trim()) &&
      !/^([-*_])\1{2,}$/.test(lines[i].trim()) &&
      !(lines[i].trim().includes("|") && i + 1 < lines.length && isTableDivider(lines[i + 1]))
    ) {
      paraLines.push(lines[i].trim());
      i += 1;
    }
    nodes.push(
      <p key={`p-${i}`} className="my-3 text-sm leading-relaxed text-foreground/90">
        {renderInlineTokens(paraLines.join(" "), `p-${i}`, onNavigateLink)}
      </p>
    );
  }

  return <div className={cn("docs-markdown-body max-w-none", className)}>{nodes}</div>;
};
