import React from "react";
import { IconTypography } from "@tabler/icons-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  FONT_OPTIONS,
  FONT_SLOTS,
  resolveFontStack,
  type FontSlotId,
} from "../fontCatalog";

export interface FontFamilySlotsProps {
  value: Record<FontSlotId, string>;
  onChange: (slot: FontSlotId, fontId: string) => void;
}

const FONT_SELECT_OPTIONS = FONT_OPTIONS.map((font) => ({
  value: font.id,
  label: font.label,
  subtitle: font.kind === "mono" ? "Monoespaçada" : "Sans-serif",
}));

const PREVIEW_SAMPLES: Record<FontSlotId, { label: string; sample: string }> = {
  body: {
    label: "Corpo",
    sample: "A gestão integrada de operações começa com informação clara e acessível.",
  },
  menu: {
    label: "Menu",
    sample: "Painel · Projetos · Tarefas · Relatórios · Configurações",
  },
  heading: {
    label: "Título",
    sample: "Relatório consolidado de novembro",
  },
  mono: {
    label: "Código",
    sample: 'const id = "9U7-XYA"; // 2026-11-24 14:32',
  },
};

export const FontFamilySlots: React.FC<FontFamilySlotsProps> = ({ value, onChange }) => {
  return (
    <Card className="border-border">
      <CardHeader className="pb-3">
        <CardTitle className="text-sm flex items-center gap-2">
          <IconTypography size={16} className="text-primary" />
          <span>Famílias de Fonte por Região</span>
        </CardTitle>
        <CardDescription className="text-xs">
          Escolha a fonte de cada região. A prévia abaixo atualiza em tempo real.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {FONT_SLOTS.map((slot) => {
            const selectedId = value[slot.id];
            const selectedFont = FONT_OPTIONS.find((font) => font.id === selectedId);
            return (
              <div
                key={slot.id}
                className="rounded-lg border border-border/60 bg-muted/20 p-3 space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-foreground">{slot.label}</div>
                    <div className="text-[10px] text-muted-foreground leading-snug">
                      {slot.description}
                    </div>
                  </div>
                  <span
                    className="shrink-0 rounded border border-border bg-background px-2 py-1 text-[10px] text-muted-foreground"
                    style={{ fontFamily: resolveFontStack(selectedId) }}
                  >
                    Aa
                  </span>
                </div>
                <SearchableSelect
                  options={FONT_SELECT_OPTIONS}
                  value={selectedId}
                  onChange={(fontId) => {
                    if (fontId) onChange(slot.id, fontId);
                  }}
                  placeholder="Selecione a fonte"
                  searchPlaceholder="Buscar fonte..."
                  clearable={false}
                />
                {selectedFont && (
                  <p className="text-[10px] text-muted-foreground leading-snug">
                    {selectedFont.description}
                  </p>
                )}
              </div>
            );
          })}
        </div>

        <div className="rounded-lg border border-border bg-background p-4 space-y-3">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
            Prévia em tempo real
          </div>
          {FONT_SLOTS.map((slot) => (
            <div key={slot.id} className="space-y-0.5">
              <div className="text-[10px] text-muted-foreground">{PREVIEW_SAMPLES[slot.id].label}</div>
              <div
                className="text-sm text-foreground"
                style={{ fontFamily: `var(${slot.cssVar})` }}
              >
                {PREVIEW_SAMPLES[slot.id].sample}
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
};
