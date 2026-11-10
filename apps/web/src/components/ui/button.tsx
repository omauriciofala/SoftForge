import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center whitespace-nowrap rounded-md text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow hover:bg-primary/90",
        destructive: "bg-destructive text-destructive-foreground shadow-sm hover:bg-destructive/90",
        outline: "border border-input bg-background shadow-sm hover:bg-accent hover:text-accent-foreground",
        secondary: "bg-secondary text-secondary-foreground shadow-sm hover:bg-secondary/80",
        ghost: "hover:bg-accent hover:text-accent-foreground",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        default: "h-9 px-4 py-2",
        sm: "h-8 rounded-md px-3 text-xs",
        lg: "h-10 rounded-md px-8",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

function extractButtonText(node: React.ReactNode): string {
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(extractButtonText).join(" ");
  }
  if (React.isValidElement(node) && node.props && node.props.children) {
    return extractButtonText(node.props.children);
  }
  return "";
}

function isButtonVisibleAndEnabled(btn: HTMLButtonElement): boolean {
  if (btn.disabled || btn.getAttribute("aria-disabled") === "true") {
    return false;
  }
  if (btn.closest("[hidden], .hidden, [aria-hidden='true']")) {
    return false;
  }
  if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
    const style = window.getComputedStyle(btn);
    if (style.display === "none" || style.visibility === "hidden") {
      return false;
    }
  }
  return true;
}

function isExplicitSaveButton(btn: HTMLButtonElement): boolean {
  if (btn.getAttribute("data-sf-save-button") === "true") {
    return true;
  }
  const text = (btn.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
  return text === "salvar";
}

function findSaveButtonInScope(scope: ParentNode): HTMLButtonElement | null {
  const buttons = Array.from(scope.querySelectorAll<HTMLButtonElement>("button"));
  const enabledButtons = buttons.filter(isButtonVisibleAndEnabled);

  const saveButtons = enabledButtons.filter(isExplicitSaveButton);
  if (saveButtons.length > 0) {
    return saveButtons[saveButtons.length - 1];
  }

  const submitButtons = enabledButtons.filter(
    (b) => b.getAttribute("type") === "submit" && Boolean(b.closest("form")),
  );
  if (submitButtons.length > 0) {
    return submitButtons[submitButtons.length - 1];
  }

  return null;
}

/**
 * Aciona o botão "Salvar" ativo na tela seguindo a hierarquia de foco e camada:
 * 1. Formulário ou container onde está o foco atual (document.activeElement)
 * 2. Modal ou Drawer aberto no topo da pilha ([role="dialog"] / overlay z-50)
 * 3. View principal ativa (<main> / document.body)
 */
export function triggerGlobalSaveShortcut(): boolean {
  if (typeof document === "undefined") return false;

  const activeEl = document.activeElement as HTMLElement | null;

  if (activeEl && activeEl !== document.body && activeEl !== document.documentElement) {
    const closestForm = activeEl.closest("form");
    if (closestForm) {
      const btn = findSaveButtonInScope(closestForm);
      if (btn) {
        btn.click();
        return true;
      }
      if (typeof closestForm.requestSubmit === "function") {
        closestForm.requestSubmit();
        return true;
      }
    }

    let parent: HTMLElement | null = activeEl.parentElement;
    while (parent && parent !== document.body) {
      const btn = findSaveButtonInScope(parent);
      if (btn) {
        btn.click();
        return true;
      }
      if (parent.getAttribute("role") === "dialog" || parent.tagName === "MAIN") {
        break;
      }
      parent = parent.parentElement;
    }
  }

  const dialogs = Array.from(
    document.querySelectorAll<HTMLElement>(
      '[role="dialog"], .fixed.inset-0.z-50, .fixed.inset-y-0.right-0.z-50',
    ),
  );
  for (let i = dialogs.length - 1; i >= 0; i--) {
    const btn = findSaveButtonInScope(dialogs[i]);
    if (btn) {
      btn.click();
      return true;
    }
  }

  const mainScope = document.querySelector("main") ?? document.body;
  const mainBtn = findSaveButtonInScope(mainScope);
  if (mainBtn) {
    mainBtn.click();
    return true;
  }

  return false;
}

let mountedSaveButtonsCount = 0;
let globalSaveListenerAttached = false;

function handleWindowSaveKeyDown(e: KeyboardEvent): void {
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "s") {
    if (e.defaultPrevented) {
      return;
    }
    e.preventDefault();
    triggerGlobalSaveShortcut();
  }
}

export function useGlobalSaveShortcut(): void {
  React.useEffect(() => {
    if (typeof window === "undefined") return;
    mountedSaveButtonsCount += 1;
    if (!globalSaveListenerAttached) {
      window.addEventListener("keydown", handleWindowSaveKeyDown);
      globalSaveListenerAttached = true;
    }
    return () => {
      mountedSaveButtonsCount = Math.max(0, mountedSaveButtonsCount - 1);
      if (mountedSaveButtonsCount === 0 && globalSaveListenerAttached) {
        window.removeEventListener("keydown", handleWindowSaveKeyDown);
        globalSaveListenerAttached = false;
      }
    };
  }, []);
}

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, title, children, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    const normalizedLabel = extractButtonText(children)
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
    const isSaveButton =
      normalizedLabel === "salvar" || normalizedLabel === "salvando...";
    const resolvedTitle =
      title ?? (isSaveButton ? "Salvar (Ctrl + S)" : undefined);

    React.useEffect(() => {
      if (!isSaveButton || typeof window === "undefined") return;
      mountedSaveButtonsCount += 1;
      if (!globalSaveListenerAttached) {
        window.addEventListener("keydown", handleWindowSaveKeyDown);
        globalSaveListenerAttached = true;
      }
      return () => {
        mountedSaveButtonsCount = Math.max(0, mountedSaveButtonsCount - 1);
        if (mountedSaveButtonsCount === 0 && globalSaveListenerAttached) {
          window.removeEventListener("keydown", handleWindowSaveKeyDown);
          globalSaveListenerAttached = false;
        }
      };
    }, [isSaveButton]);

    return (
      <Comp
        className={cn(buttonVariants({ variant, size, className }))}
        ref={ref}
        title={resolvedTitle}
        data-sf-save-button={isSaveButton ? "true" : undefined}
        {...props}
      >
        {children}
      </Comp>
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
