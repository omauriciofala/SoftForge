/**
 * Classes canônicas das bolhas e elementos internos do chat do App Conversa.
 * Mantém as mensagens de saída do operador em tom pastel suave compatível com White-Labeling
 * (bg-primary/10 + borda sutil + texto escuro), preservando contraste em claro e escuro.
 */

export function getChatBubbleSurfaceClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-primary/10 dark:bg-primary/20 border border-primary/25 dark:border-primary/35 text-foreground rounded-tr-xs"
    : "bg-card border border-border text-foreground rounded-tl-xs";
}

export function getChatStorageChipClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-background/85 dark:bg-background/50 border border-primary/20 hover:bg-background text-muted-foreground hover:text-foreground"
    : "bg-muted hover:bg-muted/80 text-muted-foreground hover:text-foreground";
}

export function getChatDocumentCardClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-background/80 dark:bg-background/45 border-primary/20 text-foreground"
    : "bg-muted/50 border-border text-foreground";
}

export function getChatDocumentIconBoxClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-card border-primary/20"
    : "bg-background border-border";
}

export function getChatDocumentSecondaryBtnClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-card border-primary/25 hover:bg-muted/70 text-foreground"
    : "bg-background border-border hover:bg-muted text-foreground";
}

export function getChatDocumentDownloadBtnClass(isOutbound: boolean): string {
  return isOutbound
    ? "bg-primary/15 hover:bg-primary/25 text-primary border-primary/30"
    : "bg-primary text-primary-foreground border-primary hover:opacity-90";
}
