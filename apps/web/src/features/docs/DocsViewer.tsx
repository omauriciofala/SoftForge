import React, { useEffect, useMemo, useState } from "react";
import {
  IconArrowLeft,
  IconArrowRight,
  IconBook2,
  IconCheck,
  IconCopy,
  IconFileText,
  IconSearch,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { updateDocumentTitle, useRouter } from "@/core/router";
import { DOCS_DATA, type DocArticle } from "./docsData";

interface DocsViewerProps {
  onClose: () => void;
}

export const DocsViewer: React.FC<DocsViewerProps> = ({ onClose }) => {
  const { segments, search, navigate } = useRouter();
  const [lang, setLang] = useState<"pt-br" | "en">(() => {
    const params = new URLSearchParams(search);
    return params.get("lang") === "en" ? "en" : "pt-br";
  });
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [copiedCodeIdx, setCopiedCodeIdx] = useState<number | null>(null);

  const locale = DOCS_DATA[lang];
  const routeArticleSlug = segments[1] || "inicio-rapido";

  // Localiza o artigo ativo a partir da URL (fallback para o primeiro artigo)
  const activeArticle: DocArticle = useMemo(() => {
    for (const cat of locale.categories) {
      const found = cat.articles.find(
        (a) => a.id.toLowerCase() === routeArticleSlug.toLowerCase()
      );
      if (found) {
        return found;
      }
    }
    return locale.categories[0].articles[0];
  }, [locale, routeArticleSlug]);

  useEffect(() => {
    if (!segments[1] || segments[1] !== activeArticle.id) {
      navigate(`/docs/${activeArticle.id}${lang === "en" ? "?lang=en" : ""}`, {
        replace: true,
      });
    }
  }, [segments, activeArticle.id, lang, navigate]);

  useEffect(() => {
    updateDocumentTitle(`${activeArticle.title} · Docs`);
  }, [activeArticle.title]);

  const selectArticle = (articleId: string) => {
    navigate(`/docs/${articleId}${lang === "en" ? "?lang=en" : ""}`);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  const switchLang = (nextLang: "pt-br" | "en") => {
    setLang(nextLang);
    navigate(`/docs/${activeArticle.id}${nextLang === "en" ? "?lang=en" : ""}`, {
      replace: true,
    });
  };

  const filteredCategories = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return locale.categories;
    return locale.categories
      .map((cat) => ({
        ...cat,
        articles: cat.articles.filter(
          (art) =>
            art.title.toLowerCase().includes(q) ||
            art.summary.toLowerCase().includes(q) ||
            art.category.toLowerCase().includes(q) ||
            art.content.toLowerCase().includes(q)
        ),
      }))
      .filter((cat) => cat.articles.length > 0);
  }, [locale.categories, searchQuery]);

  // Lista linear de artigos para paginação anterior / próximo
  const allArticles = useMemo(
    () => locale.categories.flatMap((c) => c.articles),
    [locale.categories]
  );
  const currentIndex = allArticles.findIndex((a) => a.id === activeArticle.id);
  const prevArticle = currentIndex > 0 ? allArticles[currentIndex - 1] : null;
  const nextArticle =
    currentIndex < allArticles.length - 1 ? allArticles[currentIndex + 1] : null;

  const handleCopyCode = (codeText: string, idx: number) => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      void navigator.clipboard.writeText(codeText);
      setCopiedCodeIdx(idx);
      window.setTimeout(() => {
        setCopiedCodeIdx((prev) => (prev === idx ? null : prev));
      }, 1800);
    }
  };

  // Renderizador inline para `code`, **negrito**, *itálico* e [links](url)
  const renderInline = (text: string, keyPrefix: string): React.ReactNode[] => {
    const tokenRegex =
      /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*|\[[^\]]+\]\([^)]+\))/g;
    const parts = text.split(tokenRegex);
    return parts.map((part, idx) => {
      const key = `${keyPrefix}-${idx}`;
      if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
        return (
          <code
            key={key}
            className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs font-medium text-foreground border border-border/60"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
        return (
          <strong key={key} className="font-semibold text-foreground">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
        return (
          <em key={key} className="italic text-foreground/90">
            {part.slice(1, -1)}
          </em>
        );
      }
      const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (linkMatch) {
        const [, label, href] = linkMatch;
        const isInternalDoc = href.startsWith("/docs/") || href.startsWith("./");
        return (
          <a
            key={key}
            href={href}
            target={isInternalDoc ? undefined : "_blank"}
            rel={isInternalDoc ? undefined : "noreferrer"}
            onClick={(e) => {
              if (href.startsWith("/docs/")) {
                e.preventDefault();
                const targetSlug = href.replace("/docs/", "").split("?")[0];
                selectArticle(targetSlug);
              }
            }}
            className="font-medium text-primary underline underline-offset-4 hover:text-primary/80"
          >
            {label}
          </a>
        );
      }
      return <React.Fragment key={key}>{part}</React.Fragment>;
    });
  };

  // Renderizador rico de Markdown (cabeçalhos, blocos de código, tabelas GFM, citações e listas)
  const renderContent = (rawText: string) => {
    const lines = rawText.trim().split("\n");
    const elements: React.ReactNode[] = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      // 1. Bloco de Código (```lang ... ```)
      if (trimmed.startsWith("```")) {
        const codeLang = trimmed.replace("```", "").trim();
        const codeBuffer: string[] = [];
        const startIdx = i;
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeBuffer.push(lines[i]);
          i += 1;
        }
        i += 1; // Consome linha de fechamento ```
        const codeString = codeBuffer.join("\n");
        const isCopied = copiedCodeIdx === startIdx;
        elements.push(
          <div key={`code-${startIdx}`} className="relative my-4 group">
            <div className="flex items-center justify-between rounded-t-lg border border-b-0 border-zinc-800 bg-zinc-900 px-3 py-1.5 text-[11px] font-mono text-zinc-400">
              <span className="uppercase">{codeLang || "text"}</span>
              <button
                type="button"
                onClick={() => handleCopyCode(codeString, startIdx)}
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-zinc-300 hover:bg-zinc-800 hover:text-white transition-colors"
                title="Copiar código"
              >
                {isCopied ? (
                  <>
                    <IconCheck className="h-3.5 w-3.5 text-emerald-400" />
                    <span className="text-emerald-400">Copiado</span>
                  </>
                ) : (
                  <>
                    <IconCopy className="h-3.5 w-3.5" />
                    <span>Copiar</span>
                  </>
                )}
              </button>
            </div>
            <pre className="whitespace-pre-wrap break-words rounded-b-lg bg-zinc-950 p-4 text-xs font-mono text-zinc-100 border border-zinc-800 overflow-x-auto">
              <code className="whitespace-pre-wrap break-words">{codeString}</code>
            </pre>
          </div>
        );
        continue;
      }

      // 2. Tabela Markdown (| col1 | col2 |)
      if (
        trimmed.startsWith("|") &&
        trimmed.endsWith("|") &&
        i + 1 < lines.length &&
        lines[i + 1].trim().startsWith("|") &&
        lines[i + 1].includes("---")
      ) {
        const tableStart = i;
        const parseRow = (rowLine: string) =>
          rowLine
            .trim()
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map((cell) => cell.trim());

        const headers = parseRow(lines[i]);
        i += 2; // Pula cabeçalho e linha separadora | :--- |
        const rows: string[][] = [];
        while (
          i < lines.length &&
          lines[i].trim().startsWith("|") &&
          lines[i].trim().endsWith("|")
        ) {
          rows.push(parseRow(lines[i]));
          i += 1;
        }

        elements.push(
          <div
            key={`table-${tableStart}`}
            className="my-5 overflow-x-auto rounded-lg border border-border"
          >
            <table className="w-full border-collapse text-left text-sm">
              <thead className="bg-muted/60 border-b border-border">
                <tr>
                  {headers.map((h, hIdx) => (
                    <th
                      key={`th-${tableStart}-${hIdx}`}
                      className="px-3.5 py-2.5 font-semibold text-foreground"
                    >
                      {renderInline(h, `th-${tableStart}-${hIdx}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((row, rIdx) => (
                  <tr
                    key={`tr-${tableStart}-${rIdx}`}
                    className="odd:bg-background even:bg-muted/20 hover:bg-muted/40 transition-colors"
                  >
                    {row.map((cell, cIdx) => (
                      <td
                        key={`td-${tableStart}-${rIdx}-${cIdx}`}
                        className="px-3.5 py-2 text-muted-foreground align-top"
                      >
                        {renderInline(cell, `td-${tableStart}-${rIdx}-${cIdx}`)}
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

      // 3. Blockquote (> ...)
      if (trimmed.startsWith(">")) {
        const quoteStart = i;
        const quoteLines: string[] = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        elements.push(
          <blockquote
            key={`quote-${quoteStart}`}
            className="my-4 border-l-4 border-primary bg-primary/5 px-4 py-3 text-sm text-foreground/90 rounded-r-md space-y-1"
          >
            {quoteLines.map((ql, qIdx) => (
              <p key={`ql-${quoteStart}-${qIdx}`} className="leading-relaxed">
                {renderInline(ql, `ql-${quoteStart}-${qIdx}`)}
              </p>
            ))}
          </blockquote>
        );
        continue;
      }

      // 4. Cabeçalhos (####, ###, ##)
      if (trimmed.startsWith("#### ")) {
        elements.push(
          <h4
            key={`h4-${i}`}
            className="text-base font-semibold text-foreground mt-5 mb-1.5"
          >
            {renderInline(trimmed.slice(5), `h4-${i}`)}
          </h4>
        );
        i += 1;
        continue;
      }
      if (trimmed.startsWith("### ")) {
        elements.push(
          <h3
            key={`h3-${i}`}
            className="text-lg font-bold text-foreground mt-6 mb-2"
          >
            {renderInline(trimmed.slice(4), `h3-${i}`)}
          </h3>
        );
        i += 1;
        continue;
      }
      if (trimmed.startsWith("## ")) {
        elements.push(
          <h2
            key={`h2-${i}`}
            className="text-xl font-bold text-foreground mt-8 mb-3 border-b border-border pb-2"
          >
            {renderInline(trimmed.slice(3), `h2-${i}`)}
          </h2>
        );
        i += 1;
        continue;
      }

      // 5. Listas não ordenadas (- ou *)
      if (/^\s*[-*]\s+/.test(line)) {
        const indent = line.match(/^(\s*)/)?.[1].length || 0;
        const content = line.replace(/^\s*[-*]\s+/, "");
        elements.push(
          <li
            key={`ul-${i}`}
            style={{ marginLeft: `${Math.min(48, 20 + indent * 8)}px` }}
            className="list-disc text-sm text-muted-foreground my-1.5 leading-relaxed"
          >
            {renderInline(content, `ul-${i}`)}
          </li>
        );
        i += 1;
        continue;
      }

      // 6. Listas numeradas (1. )
      if (/^\s*\d+\.\s+/.test(line)) {
        const numMatch = line.match(/^\s*(\d+)\.\s+(.*)$/);
        const numLabel = numMatch ? numMatch[1] : "•";
        const content = numMatch ? numMatch[2] : trimmed;
        elements.push(
          <div
            key={`ol-${i}`}
            className="flex items-start gap-2.5 ml-2 my-1.5 text-sm text-muted-foreground leading-relaxed"
          >
            <span className="font-semibold text-foreground shrink-0">
              {numLabel}.
            </span>
            <div>{renderInline(content, `ol-${i}`)}</div>
          </div>
        );
        i += 1;
        continue;
      }

      // 7. Divisor horizontal (---)
      if (trimmed === "---") {
        elements.push(<hr key={`hr-${i}`} className="my-6 border-border" />);
        i += 1;
        continue;
      }

      // 8. Parágrafo comum
      if (trimmed.length > 0) {
        elements.push(
          <p
            key={`p-${i}`}
            className="text-sm text-muted-foreground leading-relaxed my-2.5"
          >
            {renderInline(trimmed, `p-${i}`)}
          </p>
        );
      }
      i += 1;
    }

    return elements;
  };

  return (
    <div className="min-h-screen bg-background flex flex-col">
      {/* Top Navbar */}
      <header className="border-b border-border bg-card px-6 py-3 sticky top-0 z-30 shadow-sm flex items-center justify-between gap-4">
        <div className="flex items-center space-x-3">
          <span className="font-extrabold text-xl tracking-tight text-primary flex items-center gap-2">
            <IconBook2 className="h-5 w-5" />
            <span>SoftForge</span>
          </span>
          <span className="text-muted-foreground">/</span>
          <span className="text-xs font-semibold text-foreground">
            {locale.navTitle} ({allArticles.length})
          </span>
        </div>

        <div className="flex items-center space-x-3">
          {/* Seletor de Idioma */}
          <div className="flex items-center rounded-lg border border-border bg-muted/40 p-0.5 text-xs font-medium">
            <button
              type="button"
              onClick={() => switchLang("pt-br")}
              className={`px-2.5 py-1 rounded-md transition-colors ${
                lang === "pt-br"
                  ? "bg-background text-foreground shadow-sm font-semibold"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              🇧🇷 PT-BR
            </button>
            <button
              type="button"
              onClick={() => switchLang("en")}
              className={`px-2.5 py-1 rounded-md transition-colors ${
                lang === "en"
                  ? "bg-background text-foreground shadow-sm font-semibold"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              🇺🇸 EN
            </button>
          </div>

          <Button variant="default" size="sm" onClick={onClose}>
            {locale.backToApp}
          </Button>
        </div>
      </header>

      {/* Main Layout with Sidebar */}
      <div className="flex-1 flex max-w-7xl w-full mx-auto">
        {/* Left Sidebar */}
        <aside className="w-80 border-r border-border p-5 space-y-5 hidden md:block shrink-0 sticky top-14 h-[calc(100vh-3.5rem)] overflow-y-auto">
          {/* Busca Rápida de Capítulos */}
          <div className="relative">
            <IconSearch className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={locale.searchPlaceholder}
              className="w-full rounded-md border border-border bg-background pl-9 pr-8 py-1.5 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                title="Limpar busca"
              >
                <IconX className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <nav className="space-y-6">
            {filteredCategories.map((category) => (
              <div key={category.name} className="space-y-1.5">
                <h4 className="text-[11px] font-bold uppercase tracking-wider text-muted-foreground px-2">
                  {category.name}
                </h4>
                <div className="space-y-0.5">
                  {category.articles.map((article) => {
                    const isActive = article.id === activeArticle.id;
                    const articleHref = `/docs/${article.id}${
                      lang === "en" ? "?lang=en" : ""
                    }`;
                    return (
                      <a
                        key={article.id}
                        href={articleHref}
                        onClick={(e) => {
                          if (
                            !e.metaKey &&
                            !e.ctrlKey &&
                            !e.shiftKey &&
                            e.button === 0
                          ) {
                            e.preventDefault();
                            selectArticle(article.id);
                          }
                        }}
                        className={`w-full text-left px-2.5 py-1.5 rounded-md text-xs transition-colors flex items-center justify-between gap-2 ${
                          isActive
                            ? "bg-primary/10 text-primary font-semibold border border-primary/20"
                            : "text-muted-foreground hover:bg-muted hover:text-foreground"
                        }`}
                      >
                        <span className="truncate">{article.title}</span>
                        {isActive && (
                          <span className="h-1.5 w-1.5 rounded-full bg-primary shrink-0" />
                        )}
                      </a>
                    );
                  })}
                </div>
              </div>
            ))}

            {filteredCategories.length === 0 && (
              <p className="text-xs text-muted-foreground px-2 py-4">
                Nenhum capítulo encontrado para &ldquo;{searchQuery}&rdquo;.
              </p>
            )}
          </nav>
        </aside>

        {/* Article Content Viewer */}
        <main className="flex-1 p-6 md:p-10 max-w-4xl space-y-6 min-w-0">
          {/* Seletor Mobile */}
          <div className="md:hidden">
            <select
              value={activeArticle.id}
              onChange={(e) => selectArticle(e.target.value)}
              className="w-full rounded-md border border-border bg-card px-3 py-2 text-sm text-foreground"
            >
              {locale.categories.map((cat) => (
                <optgroup key={cat.name} label={cat.name}>
                  {cat.articles.map((art) => (
                    <option key={art.id} value={art.id}>
                      {art.title}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </div>

          {/* Cabeçalho Desencaixotado (Padrão Tabler DESIGN.md) */}
          <div className="space-y-2 border-b border-border pb-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <span className="font-semibold uppercase tracking-wider text-primary">
                {activeArticle.category}
              </span>
              {activeArticle.sourcePath && (
                <span className="inline-flex items-center gap-1 font-mono text-[11px] text-muted-foreground">
                  <IconFileText className="h-3.5 w-3.5" />
                  {activeArticle.sourcePath}
                </span>
              )}
            </div>
            <h1 className="text-2xl md:text-3xl font-extrabold tracking-tight text-foreground">
              {activeArticle.title}
            </h1>
            <p className="text-sm text-muted-foreground leading-relaxed">
              {activeArticle.summary}
            </p>
          </div>

          {/* Article Body */}
          <Card className="p-6 md:p-8 bg-card/60 border-border">
            <div className="max-w-none">{renderContent(activeArticle.content)}</div>
          </Card>

          {/* Pagination Footer */}
          <div className="flex items-center justify-between pt-6 border-t border-border gap-4">
            {prevArticle ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => selectArticle(prevArticle.id)}
                className="inline-flex items-center gap-1.5"
              >
                <IconArrowLeft className="h-4 w-4" />
                <span>{prevArticle.title}</span>
              </Button>
            ) : (
              <div />
            )}

            {nextArticle && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => selectArticle(nextArticle.id)}
                className="inline-flex items-center gap-1.5"
              >
                <span>{nextArticle.title}</span>
                <IconArrowRight className="h-4 w-4" />
              </Button>
            )}
          </div>
        </main>
      </div>
    </div>
  );
};
