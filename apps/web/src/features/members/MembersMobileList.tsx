import React, { useState } from "react";
import { Button } from "@/components/ui/button";

const LIST_STEP = 50;

export interface MembersMobileItem {
  id: string;
  name: string;
  email: string;
  role: string;
  scope: string;
  status: React.ReactNode;
  actions: React.ReactNode;
}

/** Usuários em cartões, no celular. A tabela do computador não cabe na tela. */
export const MembersMobileList: React.FC<{ items: MembersMobileItem[] }> = ({ items }) => {
  const [limit, setLimit] = useState(LIST_STEP);
  return (
    <div className="space-y-2">
      <ul aria-label="Usuários" className="space-y-2">
        {items.slice(0, limit).map((item) => (
          <li
            key={item.id}
            className="flex items-start gap-2 rounded-xl border border-border bg-card py-3 pl-3.5 pr-1.5"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <p className="truncate text-sm font-semibold text-foreground">{item.name}</p>
              <p className="truncate text-sm text-muted-foreground">{item.email}</p>
              <p className="text-sm text-foreground">
                {item.role} · {item.scope}
              </p>
              {item.status}
            </div>
            <div className="shrink-0 [&_button]:h-11 [&_button]:w-11">{item.actions}</div>
          </li>
        ))}
      </ul>
      {items.length > limit && (
        <Button
          type="button"
          variant="outline"
          onClick={() => setLimit((current) => current + LIST_STEP)}
          className="h-12 w-full"
        >
          Mostrar mais ({items.length - limit})
        </Button>
      )}
    </div>
  );
};
