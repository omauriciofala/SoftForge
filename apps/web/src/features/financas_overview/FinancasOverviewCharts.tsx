import React, { useMemo, useState } from "react";
import { IconRefresh } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface DailyCashFlowPoint {
  date: string;
  label: string;
  inflows: number;
  outflows: number;
  balance: number;
}

export interface RevenuePoint {
  key: string;
  label: string;
  amount: number;
}

const MASKED_VALUE = "R$ •••••";

function formatBRL(value: number): string {
  return value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

function formatCompactAxis(value: number, hideValues: boolean): string {
  if (hideValues) return "•••";
  if (value === 0) return "0";
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1_000_000) {
    return `${sign}${(abs / 1_000_000).toFixed(abs % 1_000_000 === 0 ? 0 : 1)}M`;
  }
  if (abs >= 1_000) {
    return `${sign}${(abs / 1_000).toFixed(abs >= 10_000 || abs % 1_000 === 0 ? 0 : 1)}k`;
  }
  return `${sign}${Math.round(abs)}`;
}

function computeNiceScale(minVal: number, maxVal: number, ticks = 5): {
  min: number;
  max: number;
  step: number;
  values: number[];
} {
  let lo = Math.min(0, minVal);
  let hi = Math.max(0, maxVal);
  if (lo === hi) {
    lo = 0;
    hi = 100;
  }
  const range = hi - lo;
  const rawStep = range / ticks;
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep || 1)));
  const norm = rawStep / mag;
  let niceFactor = 1;
  if (norm > 5) niceFactor = 10;
  else if (norm > 2) niceFactor = 5;
  else if (norm > 1) niceFactor = 2;
  const step = niceFactor * mag;
  const niceMin = Math.floor(lo / step) * step;
  const niceMax = Math.ceil(hi / step) * step;
  const values: number[] = [];
  for (let v = niceMin; v <= niceMax + step * 0.001; v += step) {
    values.push(Math.abs(v) < 1e-6 ? 0 : Number(v.toFixed(2)));
  }
  return { min: niceMin, max: niceMax, step, values };
}

function computeLabelStride(count: number): number {
  if (count <= 8) return 1;
  if (count <= 15) return 2;
  return 5;
}

interface DailyCashFlowChartProps {
  points: DailyCashFlowPoint[];
  hideValues: boolean;
  isRefreshing: boolean;
  onRefresh: () => void;
  lastUpdatedLabel: string;
}

export const DailyCashFlowChart: React.FC<DailyCashFlowChartProps> = ({
  points,
  hideValues,
  isRefreshing,
  onRefresh,
  lastUpdatedLabel,
}) => {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const chart = useMemo(() => {
    const width = 440;
    const height = 230;
    const padLeft = 48;
    const padRight = 14;
    const padTop = 18;
    const padBottom = 30;
    const innerW = width - padLeft - padRight;
    const innerH = height - padTop - padBottom;

    let minVal = 0;
    let maxVal = 0;
    for (const p of points) {
      minVal = Math.min(minVal, p.balance, -p.outflows);
      maxVal = Math.max(maxVal, p.balance, p.inflows);
    }
    const scale = computeNiceScale(minVal, maxVal, 4);
    const span = scale.max - scale.min || 1;
    const yOf = (v: number) => padTop + innerH - ((v - scale.min) / span) * innerH;
    const zeroY = yOf(0);
    const stepX = points.length > 0 ? innerW / points.length : innerW;
    const barW = Math.max(4, Math.min(14, stepX * 0.28));
    const stride = computeLabelStride(points.length);

    return {
      width,
      height,
      padLeft,
      padRight,
      padTop,
      padBottom,
      innerW,
      innerH,
      scale,
      yOf,
      zeroY,
      stepX,
      barW,
      stride,
    };
  }, [points]);

  const activePoint = activeIndex !== null ? points[activeIndex] ?? null : null;
  const linePath = points
    .map((p, i) => {
      const cx = chart.padLeft + chart.stepX * i + chart.stepX / 2;
      const cy = chart.yOf(p.balance);
      return `${i === 0 ? "M" : "L"}${cx.toFixed(1)},${cy.toFixed(1)}`;
    })
    .join(" ");

  return (
    <div className="flex flex-col flex-1 justify-between gap-4">
      <div className="relative">
        {points.length === 0 ? (
          <div className="flex h-[230px] items-center justify-center rounded-md border border-dashed border-border text-xs text-muted-foreground">
            Sem movimentações no período selecionado.
          </div>
        ) : (
          <svg
            viewBox={`0 0 ${chart.width} ${chart.height}`}
            className="w-full h-[230px] overflow-visible"
            role="img"
            aria-label="Gráfico de fluxo de caixa diário"
            onMouseLeave={() => setActiveIndex(null)}
          >
            {chart.scale.values.map((tick) => {
              const y = chart.yOf(tick);
              return (
                <g key={tick}>
                  <line
                    x1={chart.padLeft}
                    y1={y}
                    x2={chart.width - chart.padRight}
                    y2={y}
                    stroke="currentColor"
                    className={
                      tick === 0 ? "text-border" : "text-border/50"
                    }
                    strokeWidth={tick === 0 ? 1.25 : 0.75}
                    strokeDasharray={tick === 0 ? undefined : "3 3"}
                  />
                  <text
                    x={chart.padLeft - 6}
                    y={y + 3}
                    textAnchor="end"
                    className="fill-muted-foreground text-[9px] tabular-nums"
                  >
                    {formatCompactAxis(tick, hideValues)}
                  </text>
                </g>
              );
            })}

            {points.map((p, i) => {
              const cx = chart.padLeft + chart.stepX * i + chart.stepX / 2;
              const inTop = chart.yOf(Math.max(0, p.inflows));
              const inH = Math.max(0, chart.zeroY - inTop);
              const outBottom = chart.yOf(-Math.max(0, p.outflows));
              const outH = Math.max(0, outBottom - chart.zeroY);
              const isActive = activeIndex === i;
              const showLabel =
                i % chart.stride === 0 || i === points.length - 1;

              return (
                <g
                  key={p.date}
                  tabIndex={0}
                  className="outline-none cursor-pointer"
                  onMouseEnter={() => setActiveIndex(i)}
                  onFocus={() => setActiveIndex(i)}
                  onBlur={() => setActiveIndex(null)}
                  data-testid={`cf-point-${p.date}`}
                >
                  <rect
                    x={chart.padLeft + chart.stepX * i}
                    y={chart.padTop}
                    width={chart.stepX}
                    height={chart.innerH}
                    fill="transparent"
                  />
                  {isActive && (
                    <rect
                      x={chart.padLeft + chart.stepX * i + 2}
                      y={chart.padTop}
                      width={Math.max(2, chart.stepX - 4)}
                      height={chart.innerH}
                      rx={4}
                      className="fill-muted/50"
                    />
                  )}
                  {inH > 0 && (
                    <rect
                      x={cx - chart.barW - 1}
                      y={inTop}
                      width={chart.barW}
                      height={inH}
                      rx={2}
                      className="fill-emerald-500"
                    />
                  )}
                  {outH > 0 && (
                    <rect
                      x={cx + 1}
                      y={chart.zeroY}
                      width={chart.barW}
                      height={outH}
                      rx={2}
                      className="fill-rose-500"
                    />
                  )}
                  {showLabel && (
                    <text
                      x={cx}
                      y={chart.height - 10}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[9px]"
                    >
                      {p.label}
                    </text>
                  )}
                </g>
              );
            })}

            <path
              d={linePath}
              fill="none"
              className="stroke-slate-700 dark:stroke-slate-200"
              strokeWidth={1.75}
              strokeLinejoin="round"
            />
            {points.map((p, i) => {
              const cx = chart.padLeft + chart.stepX * i + chart.stepX / 2;
              const cy = chart.yOf(p.balance);
              const isActive = activeIndex === i;
              return (
                <circle
                  key={`dot-${p.date}`}
                  cx={cx}
                  cy={cy}
                  r={isActive ? 4.5 : 3}
                  className={cn(
                    "fill-slate-700 dark:fill-slate-200 stroke-card transition-all",
                    isActive && "fill-primary stroke-primary/30"
                  )}
                  strokeWidth={isActive ? 3 : 1.25}
                  pointerEvents="none"
                />
              );
            })}
          </svg>
        )}

        {activePoint && activeIndex !== null && (
          <div
            data-testid="cf-tooltip"
            className="pointer-events-none absolute top-2 z-10 rounded-md border border-border bg-card px-2.5 py-2 text-[11px] shadow-lg"
            style={{
              left:
                activeIndex > points.length / 2 ? "12px" : undefined,
              right:
                activeIndex <= points.length / 2 ? "12px" : undefined,
            }}
          >
            <div className="font-semibold text-foreground mb-1">
              {activePoint.label}
            </div>
            <div className="space-y-0.5 tabular-nums">
              <div className="flex items-center justify-between gap-3">
                <span className="text-muted-foreground">Recebimentos:</span>
                <span className="font-medium text-emerald-600 dark:text-emerald-400">
                  {hideValues ? MASKED_VALUE : formatBRL(activePoint.inflows)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-muted-foreground">Pagamentos:</span>
                <span className="font-medium text-rose-600 dark:text-rose-400">
                  {hideValues ? MASKED_VALUE : formatBRL(activePoint.outflows)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-3 border-t border-border pt-0.5 mt-0.5">
                <span className="text-muted-foreground">Saldo:</span>
                <span className="font-semibold text-foreground">
                  {hideValues ? MASKED_VALUE : formatBRL(activePoint.balance)}
                </span>
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-center gap-4 text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
            Recebimentos
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-500" />
            Pagamentos
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-3.5 rounded-full bg-slate-700 dark:bg-slate-200" />
            Saldo
          </span>
        </div>

        <div className="flex flex-col items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={isRefreshing}
            className="gap-1.5 text-xs"
          >
            <IconRefresh
              size={14}
              className={cn(isRefreshing && "animate-spin")}
            />
            Atualizar gráfico
          </Button>
          <span className="text-[11px] text-muted-foreground tabular-nums">
            Última atualização: {lastUpdatedLabel}
          </span>
        </div>
      </div>
    </div>
  );
};

interface RevenueChartProps {
  points: RevenuePoint[];
  hideValues: boolean;
  isRefreshing: boolean;
  onRefresh: () => void;
  lastUpdatedLabel: string;
}

export const RevenueChart: React.FC<RevenueChartProps> = ({
  points,
  hideValues,
  isRefreshing,
  onRefresh,
  lastUpdatedLabel,
}) => {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const chart = useMemo(() => {
    const width = 440;
    const height = 230;
    const padLeft = 48;
    const padRight = 14;
    const padTop = 18;
    const padBottom = 30;
    const innerW = width - padLeft - padRight;
    const innerH = height - padTop - padBottom;

    let maxVal = 0;
    for (const p of points) {
      maxVal = Math.max(maxVal, p.amount);
    }
    const scale = computeNiceScale(0, maxVal || 100, 4);
    const span = scale.max - scale.min || 1;
    const yOf = (v: number) => padTop + innerH - ((v - scale.min) / span) * innerH;
    const zeroY = yOf(0);
    const stepX = points.length > 0 ? innerW / points.length : innerW;
    const barW = Math.max(6, Math.min(34, stepX * 0.56));
    const stride = computeLabelStride(points.length);

    return {
      width,
      height,
      padLeft,
      padRight,
      padTop,
      padBottom,
      innerW,
      innerH,
      scale,
      yOf,
      zeroY,
      stepX,
      barW,
      stride,
    };
  }, [points]);

  const activePoint = activeIndex !== null ? points[activeIndex] ?? null : null;

  return (
    <div className="flex flex-col flex-1 justify-between gap-4">
      <div className="relative">
        {points.length === 0 ? (
          <div className="flex h-[230px] items-center justify-center rounded-md border border-dashed border-border text-xs text-muted-foreground">
            Sem receitas no período selecionado.
          </div>
        ) : (
          <svg
            viewBox={`0 0 ${chart.width} ${chart.height}`}
            className="w-full h-[230px] overflow-visible"
            role="img"
            aria-label="Gráfico de receitas e faturamento"
            onMouseLeave={() => setActiveIndex(null)}
          >
            {chart.scale.values.map((tick) => {
              const y = chart.yOf(tick);
              return (
                <g key={tick}>
                  <line
                    x1={chart.padLeft}
                    y1={y}
                    x2={chart.width - chart.padRight}
                    y2={y}
                    stroke="currentColor"
                    className={
                      tick === 0 ? "text-border" : "text-border/50"
                    }
                    strokeWidth={tick === 0 ? 1.25 : 0.75}
                    strokeDasharray={tick === 0 ? undefined : "3 3"}
                  />
                  <text
                    x={chart.padLeft - 6}
                    y={y + 3}
                    textAnchor="end"
                    className="fill-muted-foreground text-[9px] tabular-nums"
                  >
                    {formatCompactAxis(tick, hideValues)}
                  </text>
                </g>
              );
            })}

            {points.map((p, i) => {
              const cx = chart.padLeft + chart.stepX * i + chart.stepX / 2;
              const barTop = chart.yOf(Math.max(0, p.amount));
              const barH = Math.max(0, chart.zeroY - barTop);
              const isActive = activeIndex === i;
              const showLabel =
                i % chart.stride === 0 || i === points.length - 1;

              return (
                <g
                  key={p.key}
                  tabIndex={0}
                  className="outline-none cursor-pointer"
                  onMouseEnter={() => setActiveIndex(i)}
                  onFocus={() => setActiveIndex(i)}
                  onBlur={() => setActiveIndex(null)}
                  data-testid={`rev-point-${p.key}`}
                >
                  <rect
                    x={chart.padLeft + chart.stepX * i}
                    y={chart.padTop}
                    width={chart.stepX}
                    height={chart.innerH}
                    fill="transparent"
                  />
                  {isActive && (
                    <rect
                      x={chart.padLeft + chart.stepX * i + 2}
                      y={chart.padTop}
                      width={Math.max(2, chart.stepX - 4)}
                      height={chart.innerH}
                      rx={4}
                      className="fill-muted/50"
                    />
                  )}
                  {barH > 0 ? (
                    <rect
                      x={cx - chart.barW / 2}
                      y={barTop}
                      width={chart.barW}
                      height={barH}
                      rx={3}
                      className={cn(
                        "fill-emerald-500 transition-opacity",
                        activeIndex !== null && !isActive && "opacity-70"
                      )}
                    />
                  ) : (
                    <line
                      x1={cx - chart.barW / 2}
                      y1={chart.zeroY}
                      x2={cx + chart.barW / 2}
                      y2={chart.zeroY}
                      className="stroke-emerald-500/40"
                      strokeWidth={2}
                    />
                  )}
                  {showLabel && (
                    <text
                      x={cx}
                      y={chart.height - 10}
                      textAnchor="middle"
                      className="fill-muted-foreground text-[9px]"
                    >
                      {p.label}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        )}

        {activePoint && activeIndex !== null && (
          <div
            data-testid="rev-tooltip"
            className="pointer-events-none absolute top-2 z-10 rounded-md border border-border bg-card px-2.5 py-2 text-[11px] shadow-lg"
            style={{
              left:
                activeIndex > points.length / 2 ? "12px" : undefined,
              right:
                activeIndex <= points.length / 2 ? "12px" : undefined,
            }}
          >
            <div className="font-semibold text-foreground mb-0.5">
              {activePoint.label}
            </div>
            <div className="flex items-center justify-between gap-3 tabular-nums">
              <span className="text-muted-foreground">Faturamento:</span>
              <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                {hideValues ? MASKED_VALUE : formatBRL(activePoint.amount)}
              </span>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <div className="flex items-center justify-center gap-4 text-[11px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
            Faturamento
          </span>
        </div>

        <div className="flex flex-col items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={isRefreshing}
            className="gap-1.5 text-xs"
          >
            <IconRefresh
              size={14}
              className={cn(isRefreshing && "animate-spin")}
            />
            Atualizar gráfico
          </Button>
          <span className="text-[11px] text-muted-foreground tabular-nums">
            Última atualização: {lastUpdatedLabel}
          </span>
        </div>
      </div>
    </div>
  );
};
