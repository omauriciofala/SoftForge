import * as React from "react";
import { cn } from "@/lib/utils";

export type StatusBadgeVariant =
  | "primary"
  | "success"
  | "warning"
  | "danger"
  | "info"
  | "purple"
  | "neutral";

const VARIANT_CLASSES: Record<StatusBadgeVariant, string> = {
  primary:
    "bg-primary/10 text-primary border-primary/20 dark:bg-primary/20 dark:border-primary/30",
  success:
    "bg-emerald-500/10 text-emerald-700 border-emerald-500/20 dark:text-emerald-400 dark:bg-emerald-500/15",
  warning:
    "bg-amber-500/10 text-amber-700 border-amber-500/25 dark:text-amber-400 dark:bg-amber-500/15",
  danger:
    "bg-red-500/10 text-red-700 border-red-500/20 dark:text-red-400 dark:bg-red-500/15",
  info:
    "bg-sky-500/10 text-sky-700 border-sky-500/20 dark:text-sky-400 dark:bg-sky-500/15",
  purple:
    "bg-violet-500/10 text-violet-700 border-violet-500/20 dark:text-violet-400 dark:bg-violet-500/15",
  neutral: "bg-muted text-muted-foreground border-border",
};

const DOT_CLASSES: Record<StatusBadgeVariant, string> = {
  primary: "bg-primary",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-red-500",
  info: "bg-sky-500",
  purple: "bg-violet-500",
  neutral: "bg-muted-foreground",
};

export interface StatusBadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: StatusBadgeVariant;
  dot?: boolean;
  icon?: React.ReactNode;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  variant = "neutral",
  dot = false,
  icon,
  children,
  className,
  ...props
}) => {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold leading-tight",
        VARIANT_CLASSES[variant],
        className
      )}
      {...props}
    >
      {dot && <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", DOT_CLASSES[variant])} />}
      {icon && <span className="shrink-0">{icon}</span>}
      <span>{children}</span>
    </span>
  );
};
