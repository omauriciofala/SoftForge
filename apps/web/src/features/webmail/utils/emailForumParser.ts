import type { EmailAddressEntry, WebmailMessageDetail } from "../webmailApi";

export interface SplitEmailResult {
  freshHtml: string;
  quotedHtml: string;
  hasQuoted: boolean;
}

export interface TopicReplyTargets {
  recipients: EmailAddressEntry[];
  primaryRecipient: EmailAddressEntry | null;
  replySubject: string;
  inReplyTo: string[];
  references: string[];
}

const SUBJECT_PREFIX_RE = /^(?:\s*(?:re|res|enc|fwd|fw|aw)(?:\[\d+\])?\s*:\s*)+/i;

const FORBIDDEN_TAGS = new Set([
  "script",
  "style",
  "iframe",
  "frame",
  "frameset",
  "object",
  "embed",
  "applet",
  "form",
  "input",
  "button",
  "select",
  "textarea",
  "meta",
  "link",
  "base",
  "title",
  "head",
  "noscript",
]);

const URL_ATTRS = new Set(["href", "src", "xlink:href", "action", "poster"]);

const QUOTE_LINE_PATTERNS: RegExp[] = [
  /^Em\s+.{4,220}escreveu\s*:\s*$/i,
  /^On\s+.{4,220}wrote\s*:\s*$/i,
  /^El\s+.{4,220}escribi[oó]\s*:\s*$/i,
  /^-{2,}\s*(?:Original Message|Mensagem original|Forwarded message|Mensagem encaminhada)\s*-{2,}/i,
  /^_{6,}\s*$/,
];

const OUTLOOK_HEADER_BLOCK_RE =
  /^(?:De|From)\s*:\s*.+(?:\r?\n|\s+)(?:Enviad[ao]\s+em|Sent|Date|Data)\s*:\s*/i;

export function escapeHtmlText(raw: string): string {
  return raw
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/**
 * Remove prefixos repetidos de resposta/encaminhamento (Re:, RES:, Enc:, Fwd:, FW:, Aw:)
 * apenas para exibição limpa do título do Tópico.
 */
export function cleanTopicSubject(rawSubject?: string | null): string {
  const cleaned = (rawSubject || "").trim().replace(SUBJECT_PREFIX_RE, "").trim();
  return cleaned || "(Sem assunto)";
}

/**
 * Coleta participantes únicos da conversa em ordem cronológica, enriquecendo o nome
 * quando disponível (incluindo vínculo com o cadastro único de Pessoas).
 */
export function extractTopicParticipants(
  messages: WebmailMessageDetail[]
): EmailAddressEntry[] {
  const byEmail = new Map<string, EmailAddressEntry>();

  const register = (entry: EmailAddressEntry, preferredName?: string | null) => {
    const email = (entry.email || "").trim();
    if (!email) return;
    const key = email.toLowerCase();
    const candidateName = (preferredName || entry.name || "").trim() || null;
    const existing = byEmail.get(key);
    if (!existing) {
      byEmail.set(key, { email, name: candidateName });
    } else if (!existing.name && candidateName) {
      existing.name = candidateName;
    }
  };

  for (const msg of messages) {
    msg.from_addresses.forEach((addr, idx) => {
      register(addr, idx === 0 ? msg.sender_person_name : null);
    });
    for (const addr of msg.to_addresses) register(addr);
    for (const addr of msg.cc_addresses) register(addr);
  }

  return Array.from(byEmail.values());
}

/**
 * Calcula destinatários para a caixa inline em modo Reply-All inteligente:
 * exclui os endereços do próprio usuário/conta e preserva In-Reply-To / References.
 */
export function computeDefaultTopicReplyTargets(
  targetMsg: WebmailMessageDetail,
  selfEmails: string[] = []
): TopicReplyTargets {
  const selfSet = new Set(
    [targetMsg.account_email, ...selfEmails]
      .map((e) => (e || "").trim().toLowerCase())
      .filter(Boolean)
  );

  const dedupe = (list: EmailAddressEntry[], excludeSelf: boolean): EmailAddressEntry[] => {
    const seen = new Set<string>();
    const out: EmailAddressEntry[] = [];
    for (const item of list) {
      const email = (item.email || "").trim();
      if (!email) continue;
      const key = email.toLowerCase();
      if (excludeSelf && selfSet.has(key)) continue;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ email, name: item.name || null });
    }
    return out;
  };

  const primaryPool =
    targetMsg.reply_to_addresses.length > 0
      ? targetMsg.reply_to_addresses
      : targetMsg.from_addresses;

  let primaryTargets = dedupe(primaryPool, true);
  if (primaryTargets.length === 0) {
    primaryTargets = dedupe(targetMsg.to_addresses, true);
  }
  if (primaryTargets.length === 0) {
    const fallback = targetMsg.to_addresses[0] || targetMsg.from_addresses[0];
    if (fallback?.email) {
      primaryTargets = [{ email: fallback.email.trim(), name: fallback.name || null }];
    }
  }

  const allRecipients = dedupe(
    [...primaryTargets, ...targetMsg.to_addresses, ...targetMsg.cc_addresses],
    true
  );

  const recipients = allRecipients.length > 0 ? allRecipients : primaryTargets;
  const primaryRecipient = primaryTargets[0] || recipients[0] || null;

  const baseSubject = cleanTopicSubject(targetMsg.subject);
  const rawSubject = (targetMsg.subject || "").trim();
  const replySubject = /^re\s*:/i.test(rawSubject) ? rawSubject : `Re: ${baseSubject}`;

  const inReplyTo = targetMsg.message_id_header || [];
  const references = Array.from(
    new Set([...(targetMsg.references || []), ...(targetMsg.message_id_header || [])])
  );

  return {
    recipients,
    primaryRecipient,
    replySubject,
    inReplyTo,
    references,
  };
}

function isSafeUrl(rawVal: string, tagName: string, attrName: string): boolean {
  const val = rawVal.trim().toLowerCase();
  if (!val) return true;
  if (
    val.startsWith("http://") ||
    val.startsWith("https://") ||
    val.startsWith("mailto:") ||
    val.startsWith("tel:") ||
    val.startsWith("#") ||
    val.startsWith("/")
  ) {
    return true;
  }
  if (tagName === "img" && attrName === "src") {
    return (
      val.startsWith("data:image/png") ||
      val.startsWith("data:image/jpeg") ||
      val.startsWith("data:image/jpg") ||
      val.startsWith("data:image/gif") ||
      val.startsWith("data:image/webp") ||
      val.startsWith("cid:")
    );
  }
  return false;
}

function sanitizeInlineStyle(rawStyle: string): string {
  const lower = rawStyle.toLowerCase();
  if (
    lower.includes("javascript:") ||
    lower.includes("vbscript:") ||
    lower.includes("expression(") ||
    lower.includes("-moz-binding") ||
    lower.includes("@import")
  ) {
    return "";
  }
  return rawStyle.replace(
    /position\s*:\s*(?:fixed|absolute|sticky)\s*;?/gi,
    "position: static;"
  );
}

function sanitizeElementTree(root: HTMLElement): void {
  const elements = Array.from(root.querySelectorAll("*"));
  for (const el of elements) {
    const tag = el.tagName.toLowerCase();
    if (FORBIDDEN_TAGS.has(tag)) {
      el.remove();
      continue;
    }
    const attrs = Array.from(el.attributes);
    for (const attr of attrs) {
      const lowName = attr.name.toLowerCase();
      if (lowName.startsWith("on") || lowName === "srcdoc" || lowName === "formaction") {
        el.removeAttribute(attr.name);
        continue;
      }
      if (URL_ATTRS.has(lowName) && !isSafeUrl(attr.value, tag, lowName)) {
        el.removeAttribute(attr.name);
        continue;
      }
      if (lowName === "style") {
        const cleaned = sanitizeInlineStyle(attr.value);
        if (cleaned.trim()) {
          el.setAttribute("style", cleaned);
        } else {
          el.removeAttribute("style");
        }
      }
    }
    if (tag === "a") {
      el.setAttribute("target", "_blank");
      el.setAttribute("rel", "noopener noreferrer");
    }
  }
}

/**
 * Sanitização defensiva no cliente (remove <style>, <script>, atributos on* e URLs perigosas)
 * garantindo que HTML de e-mails nunca vaze CSS global nem execute código no Modo Fórum.
 */
export function sanitizeForumHtml(rawHtml: string): string {
  if (!rawHtml.trim()) return "";
  if (typeof DOMParser === "undefined") {
    return `<pre class="whitespace-pre-wrap font-sans m-0">${escapeHtmlText(rawHtml)}</pre>`;
  }
  const parser = new DOMParser();
  const doc = parser.parseFromString(rawHtml, "text/html");
  sanitizeElementTree(doc.body);
  return doc.body.innerHTML;
}

function hasVisibleContent(container: HTMLElement): boolean {
  if ((container.textContent || "").trim().length > 0) return true;
  return Boolean(container.querySelector("img, table, hr, svg, video, audio"));
}

function trimTrailingEmptyNodes(container: HTMLElement): void {
  while (container.lastChild) {
    const last = container.lastChild;
    if (last.nodeType === Node.TEXT_NODE) {
      if (!(last.textContent || "").trim()) {
        last.remove();
        continue;
      }
      break;
    }
    if (last.nodeType === Node.ELEMENT_NODE) {
      const el = last as HTMLElement;
      const tag = el.tagName.toLowerCase();
      if (tag === "br") {
        el.remove();
        continue;
      }
      if (
        (tag === "p" || tag === "div") &&
        !(el.textContent || "").trim() &&
        !el.querySelector("img, table, hr")
      ) {
        el.remove();
        continue;
      }
    }
    break;
  }
}

function isQuoteHeaderText(text: string): boolean {
  const normalized = text.replace(/\s+/g, " ").trim();
  if (!normalized || normalized.length > 320) return false;
  if (QUOTE_LINE_PATTERNS.some((re) => re.test(normalized))) return true;
  if (OUTLOOK_HEADER_BLOCK_RE.test(text.trim())) return true;
  return false;
}

function moveFromNodeToEnd(startNode: ChildNode, targetContainer: HTMLElement): void {
  let curr: ChildNode | null = startNode;
  while (curr) {
    const next: ChildNode | null = curr.nextSibling;
    targetContainer.appendChild(curr);
    curr = next;
  }
}

function findQuoteSplitStart(body: HTMLElement): ChildNode | null {
  // 1. Containers clássicos de clientes de e-mail (Gmail, Yahoo, Proton, Zoho)
  const explicitQuote = body.querySelector(
    ".gmail_quote, .gmail_extra, .yahoo_quoted, .protonmail_quote, .zmail_extra, #divRplyFwdMsg, #appendonsend, .moz-cite-prefix"
  );
  if (explicitQuote) {
    // Se for Outlook (#divRplyFwdMsg) com <hr> imediatamente antes, inclui o <hr>
    if (
      explicitQuote.id === "divRplyFwdMsg" ||
      explicitQuote.id === "appendonsend" ||
      explicitQuote.classList.contains("moz-cite-prefix")
    ) {
      const prevEl = explicitQuote.previousElementSibling;
      if (prevEl && prevEl.tagName.toLowerCase() === "hr") {
        return prevEl;
      }
    }
    return explicitQuote;
  }

  // 2. Blockquotes de citação (<blockquote type="cite"> ou blockquote estilo SoftForge "Em ... escreveu:")
  const blockquotes = Array.from(body.querySelectorAll("blockquote"));
  for (const bq of blockquotes) {
    const typeAttr = (bq.getAttribute("type") || "").toLowerCase();
    const bqText = (bq.textContent || "").trim();
    const looksLikeReplyQuote =
      typeAttr === "cite" ||
      /^Em\s+.{4,220}escreveu\s*:/i.test(bqText) ||
      /^On\s+.{4,220}wrote\s*:/i.test(bqText) ||
      /^De\s*:\s*.+/i.test(bqText);

    if (looksLikeReplyQuote) {
      const prev = bq.previousElementSibling;
      if (prev && isQuoteHeaderText(prev.textContent || "")) {
        return prev;
      }
      return bq;
    }
  }

  // 3. Linhas de cabeçalho de citação em elementos diretos ou aninhados (div/p)
  const candidates = Array.from(body.querySelectorAll("div, p, span, hr"));
  for (const el of candidates) {
    if (el.tagName.toLowerCase() === "hr") {
      const nextEl = el.nextElementSibling;
      if (nextEl && isQuoteHeaderText(nextEl.textContent || "")) {
        return el;
      }
      continue;
    }
    if (el.children.length <= 3 && isQuoteHeaderText(el.textContent || "")) {
      return el;
    }
  }

  // 4. Último <blockquote> no fim da mensagem precedido por conteúdo inédito
  if (blockquotes.length > 0) {
    const lastBq = blockquotes[blockquotes.length - 1];
    if (lastBq.parentElement === body && !lastBq.nextElementSibling) {
      return lastBq;
    }
  }

  return null;
}

function plainTextToHtmlBlocks(rawText: string): string {
  const escaped = escapeHtmlText(rawText.trim());
  if (!escaped) return "";
  return `<div class="whitespace-pre-wrap break-words">${escaped}</div>`;
}

function splitPlainText(textBody: string): SplitEmailResult {
  const normalized = textBody.replace(/\r\n/g, "\n");
  const lines = normalized.split("\n");

  let splitIndex = -1;
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    const pair = i + 1 < lines.length ? `${line}\n${lines[i + 1].trim()}` : line;
    if (
      QUOTE_LINE_PATTERNS.some((re) => re.test(line)) ||
      OUTLOOK_HEADER_BLOCK_RE.test(pair)
    ) {
      splitIndex = i;
      break;
    }
  }

  // Bloco contíguo de linhas iniciadas por ">" no final da mensagem
  if (splitIndex === -1) {
    let end = lines.length - 1;
    while (end >= 0 && !lines[end].trim()) end -= 1;
    let quoteStart = end;
    let quoteLineCount = 0;
    while (quoteStart >= 0) {
      const l = lines[quoteStart].trim();
      if (l.startsWith(">")) {
        quoteLineCount += 1;
        quoteStart -= 1;
      } else if (!l && quoteLineCount > 0) {
        quoteStart -= 1;
      } else {
        break;
      }
    }
    if (quoteLineCount >= 2 && quoteStart >= 0) {
      splitIndex = quoteStart + 1;
    }
  }

  if (splitIndex > 0) {
    const freshPart = lines.slice(0, splitIndex).join("\n").trim();
    const quotedPart = lines.slice(splitIndex).join("\n").trim();
    if (freshPart && quotedPart) {
      return {
        freshHtml: plainTextToHtmlBlocks(freshPart),
        quotedHtml: plainTextToHtmlBlocks(quotedPart),
        hasQuoted: true,
      };
    }
  }

  return {
    freshHtml: plainTextToHtmlBlocks(normalized || "(Mensagem sem conteúdo)"),
    quotedHtml: "",
    hasQuoted: false,
  };
}

/**
 * Separa o conteúdo inédito de uma mensagem de e-mail do bloco de histórico citado
 * repetido, retornando HTML sanitizado e seguro para exibição fluida no Modo Fórum.
 */
export function splitEmailFreshAndQuoted(
  htmlBody?: string | null,
  textBody?: string | null
): SplitEmailResult {
  const rawHtml = (htmlBody || "").trim();
  if (!rawHtml) {
    return splitPlainText(textBody || "");
  }

  if (typeof DOMParser === "undefined") {
    return splitPlainText(textBody || rawHtml);
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(rawHtml, "text/html");
  sanitizeElementTree(doc.body);
  const fullSanitized = doc.body.innerHTML;

  const splitNode = findQuoteSplitStart(doc.body);
  if (!splitNode) {
    return {
      freshHtml: fullSanitized || plainTextToHtmlBlocks(textBody || "(Mensagem sem conteúdo)"),
      quotedHtml: "",
      hasQuoted: false,
    };
  }

  const quotedContainer = doc.createElement("div");
  // Sobe até o ancestral direto ou container que contém splitNode para mover irmãos posteriores corretamente
  const parent = splitNode.parentElement;
  if (
    parent &&
    (splitNode instanceof HTMLElement &&
      (splitNode.classList.contains("gmail_quote") ||
        splitNode.classList.contains("gmail_extra") ||
        splitNode.classList.contains("yahoo_quoted") ||
        splitNode.classList.contains("protonmail_quote") ||
        splitNode.classList.contains("zmail_extra")))
  ) {
    moveFromNodeToEnd(splitNode, quotedContainer);
  } else {
    moveFromNodeToEnd(splitNode, quotedContainer);
  }

  trimTrailingEmptyNodes(doc.body);

  if (hasVisibleContent(doc.body) && hasVisibleContent(quotedContainer)) {
    return {
      freshHtml: doc.body.innerHTML,
      quotedHtml: quotedContainer.innerHTML,
      hasQuoted: true,
    };
  }

  return {
    freshHtml: fullSanitized || plainTextToHtmlBlocks(textBody || "(Mensagem sem conteúdo)"),
    quotedHtml: "",
    hasQuoted: false,
  };
}

/**
 * Converte texto digitado na caixa "Responder no tópico" (incluindo citações com `> `)
 * em HTML simples compatível com clientes RFC 5322 (Gmail, Outlook, Apple Mail).
 */
export function plainReplyToHtml(text: string): string {
  const normalized = text.replace(/\r\n/g, "\n").trim();
  if (!normalized) return "";

  const lines = normalized.split("\n");
  const blocks: string[] = [];
  let quoteBuf: string[] = [];
  let paraBuf: string[] = [];

  const flushQuote = () => {
    if (quoteBuf.length === 0) return;
    blocks.push(
      `<blockquote>${quoteBuf.map((l) => escapeHtmlText(l)).join("<br/>")}</blockquote>`
    );
    quoteBuf = [];
  };

  const flushPara = () => {
    if (paraBuf.length === 0) return;
    blocks.push(`<p>${paraBuf.map((l) => escapeHtmlText(l)).join("<br/>")}</p>`);
    paraBuf = [];
  };

  for (const line of lines) {
    if (line.trimStart().startsWith(">")) {
      flushPara();
      quoteBuf.push(line.trimStart().replace(/^>\s?/, ""));
    } else if (!line.trim()) {
      flushQuote();
      flushPara();
    } else {
      flushQuote();
      paraBuf.push(line);
    }
  }
  flushQuote();
  flushPara();

  return blocks.join("\n");
}

/**
 * Extrai um trecho limpo do conteúdo novo de um post para pré-preencher a ação "Citar".
 */
export function extractPlainSnippetForQuote(msg: WebmailMessageDetail): string {
  const split = splitEmailFreshAndQuoted(msg.html_body, msg.text_body);
  let text = "";
  if (typeof DOMParser !== "undefined" && split.freshHtml) {
    const doc = new DOMParser().parseFromString(split.freshHtml, "text/html");
    text = (doc.body.textContent || "").trim();
  } else {
    text = (msg.text_body || "").trim();
  }
  const compact = text.replace(/\n{3,}/g, "\n\n").slice(0, 280).trim();
  const sender = msg.from_addresses[0]?.name || msg.from_addresses[0]?.email || "Autor";
  if (!compact) return `> ${sender}:\n`;
  const quotedLines = compact
    .split("\n")
    .map((line) => `> ${line}`)
    .join("\n");
  return `> ${sender} escreveu:\n${quotedLines}\n\n`;
}
