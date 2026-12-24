import * as React from "react";
import { cn } from "@/lib/utils";

export interface KpiCardProps {
  label: string;
  value: React.ReactNode;
  icon?: React.ReactNode;
  variant?: "default" | "success" | "warning" | "danger" | "info";
  subtitle?: string;
  className?: string;
}

const VARIANT_ICON_STYLES: Record<NonNullable<KpiCardProps["variant"]>, string> = {
  default: "bg-muted text-muted-foreground",
  success: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  warning: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  danger: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
  info: "bg-sky-500/10 text-sky-600 dark:text-sky-400",
};

export const KpiCard: React.FC<KpiCardProps> = ({
  label,
  value,
  icon,
  variant = "default",
  subtitle,
  className,
  ...rest
}) => {
  const sfAttrs = Object.fromEntries(
    Object.entries(rest as Record<string, unknown>).filter(([k]) => k.startsWith("data-sf-"))
  );
  return (
    <div
      {...sfAttrs}
      className={cn(
        "flex items-center justify-between rounded-lg border border-border bg-card px-4 py-3 shadow-2xs",
        className
      )}
    >
      <div className="min-w-0 space-y-0.5">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground truncate">
          {label}
        </p>
        <div className="text-lg font-bold tracking-tight text-foreground truncate">
          {value}
        </div>
        {subtitle && (
          <p className="text-[11px] text-muted-foreground truncate">{subtitle}</p>
        )}
      </div>
      {icon && (
        <div
          className={cn(
            "flex h-9 w-9 shrink-0 items-center justify-center rounded-lg",
            VARIANT_ICON_STYLES[variant]
          )}
        >
          {icon}
        </div>
      )}
    </div>
  );
};

export interface KpiGridProps {
  children: React.ReactNode;
  cols?: 2 | 3 | 4 | 5;
  className?: string;
}

export const KpiGrid: React.FC<KpiGridProps> = ({
  children,
  cols = 4,
  className,
  ...rest
}) => {
  const sfAttrs = Object.fromEntries(
    Object.entries(rest as Record<string, unknown>).filter(([k]) => k.startsWith("data-sf-"))
  );
  const colsClass =
    cols === 2
      ? "sm:grid-cols-2"
      : cols === 3
        ? "sm:grid-cols-3"
        : cols === 5
          ? "sm:grid-cols-2 lg:grid-cols-5"
          : "sm:grid-cols-2 lg:grid-cols-4";
  return (
    <div {...sfAttrs} className={cn("grid grid-cols-1 gap-3", colsClass, className)}>
      {children}
    </div>
  );
};
