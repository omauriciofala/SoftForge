---
name: radix-ui-design-system
description: "Padrão visual e de componentes do SoftForge (DESIGN.md — Padrão Tabler): cabeçalhos <PageHeader /> / <ListingHeader /> com border-b pb-4, <ListingFilters />, <DataTableCard />, <ActionMenu />, primitivos Radix UI com Tailwind CSS semântico + CVA, ícones @tabler/icons-react e suporte a White-Labeling."
risk: safe
source: softforge-curated
date_added: "2026-10-11"
---

# Radix UI & Tabler Design System Patterns (SoftForge — `DESIGN.md`)

> **Fonte Única da Verdade Visual:** Leia obrigatoriamente [`/DESIGN.md`](file:///var/www/dev-softforge.redepronta.com/DESIGN.md) e consulte `apps/web/src/features/design_system/DesignSystemView.tsx` (`/design-system`) antes de criar ou alterar qualquer componente ou View.

Guia oficial de construção de componentes (`apps/web/src/components/ui/`) e Views (`apps/web/src/features/<fatia>/*View.tsx`) no SoftForge, validado estaticamente por `./tools/sf-cli/target/release/sf audit-design`.

---

## 1. Regras Visuais e Arquiteturais Inegociáveis (`sf audit-design`)

1. **Ícones Exclusivamente `@tabler/icons-react`:**
   - É **estritamente proibido** importar `lucide-react` ou `@radix-ui/react-icons` em componentes ou Views novas. Use sempre `Icon*` de `@tabler/icons-react` (`stroke={1.75}` / `size={16}`).
2. **Cabeçalhos Tabler Desencaixotados (`border-b pb-4`):**
   - Toda View inicia com `<PageHeader />` ou `<ListingHeader />` (borda inferior sutil `border-b pb-4`, **sem** `<Card>` encaixotando o título).
3. **Listagens e Filtros Canônicos:**
   - Use `<ListingFilters />`, `<DataTableCard />`, `<ClearableInput />`, `<MaskedInput />` (`DD/MM/AAAA`), `<SearchableSelect />`, `<Switch />` e `<ActionMenu />` (Kebab `28x28` com ícone + rótulo).
   - **Proibido** espalhar `<Badge>` decorativos de categoria/tipo em tabelas; reserve indicadores visuais para estados acionáveis reais.
4. **Tokens Semânticos de Tema (White-Labeling):**
   - Use tokens CSS mapeados no Tailwind (`bg-primary text-primary-foreground`, `bg-muted text-muted-foreground`, `bg-card`, `border-border`, `text-destructive`) para que a personalização por tenant (`/temas`) reflita automaticamente.
5. **Concisão de Rótulos:**
   - Rótulos curtos e diretos, sem empilhar sinônimos com barra (`"P1 - Solicitante"`, `"Departamentos"`, `"Tipo de Justificativa"`).

---

## 2. Anatomia de Primitivo Headless (`Radix UI` + `Tailwind` + `CVA`)

```tsx
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { IconX } from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

export const DialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(({ className, children, ...props }, ref) => (
  <DialogPrimitive.Portal>
    <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/60 data-[state=open]:animate-in data-[state=closed]:animate-out" />
    <DialogPrimitive.Content
      ref={ref}
      className={cn(
        "fixed left-1/2 top-1/2 z-50 grid w-full max-w-lg -translate-x-1/2 -translate-y-1/2 gap-4 border border-border bg-background p-6 shadow-lg sm:rounded-lg",
        className,
      )}
      {...props}
    >
      {children}
      <DialogPrimitive.Close
        aria-label="Fechar"
        className="absolute right-4 top-4 rounded-sm opacity-70 transition-opacity hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring"
      >
        <IconX className="h-4 w-4" />
      </DialogPrimitive.Close>
    </DialogPrimitive.Content>
  </DialogPrimitive.Portal>
));
DialogContent.displayName = DialogPrimitive.Content.displayName;
```

---

## 3. Checklist Rápido antes de Entregar UI

- [ ] A View usa `<PageHeader />` ou `<ListingHeader />` + `<DataTableCard />` conforme `/DESIGN.md`?
- [ ] Todos os ícones vêm de `@tabler/icons-react` (zero `lucide-react`)?
- [ ] Nenhum `<Badge>` decorativo desnecessário foi introduzido?
- [ ] `./tools/sf-cli/target/release/sf audit-design` e `cd apps/web && npm run typecheck && npm run lint` passaram sem avisos?
