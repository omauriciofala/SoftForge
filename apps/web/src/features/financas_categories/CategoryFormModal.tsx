import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconFolderPlus, IconFolders } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";

export interface FinancasCategoryItem {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  category_type: "income" | "expense";
  parent_id: string | null;
  parent_name?: string | null;
  status: boolean;
  description?: string | null;
  entries_count: number;
  subcategories_count: number;
  total_amount: number;
  level: number;
  is_leaf: boolean;
  can_receive_entries: boolean;
  full_path: string;
  consolidated_entries_count: number;
  consolidated_total_amount: number;
}

const ROOT_PARENT_VALUE = "__root__";

const TYPE_OPTIONS: SearchableOption[] = [
  { value: "expense", label: "Despesa (Saídas — 2.x)" },
  { value: "income", label: "Receita (Entradas — 1.x)" },
];

export function suggestNextCategoryCode(
  categories: FinancasCategoryItem[],
  categoryType: "income" | "expense",
  parentId: string | null
): string {
  if (parentId) {
    const parent = categories.find((c) => c.id === parentId);
    if (!parent) return categoryType === "income" ? "1.1" : "2.1";
    const siblings = categories.filter((c) => c.parent_id === parentId);
    let maxSeq = 0;
    let width = 2;
    const prefixDot = `${parent.code}.`;
    for (const sib of siblings) {
      if (sib.code.startsWith(prefixDot)) {
        const tail = sib.code.slice(prefixDot.length);
        if (/^\d+$/.test(tail)) {
          maxSeq = Math.max(maxSeq, parseInt(tail, 10));
          width = Math.max(width, tail.length);
        }
      }
    }
    if (maxSeq === 0 && siblings.length > 0) {
      maxSeq = siblings.length;
    }
    return `${parent.code}.${String(maxSeq + 1).padStart(width, "0")}`;
  }

  const rootPrefix = categoryType === "income" ? "1" : "2";
  const roots = categories.filter(
    (c) => !c.parent_id && c.category_type === categoryType
  );
  let maxRootSeq = 0;
  for (const rt of roots) {
    const match = rt.code.match(new RegExp(`^${rootPrefix}\\.(\\d+)$`));
    if (match) {
      maxRootSeq = Math.max(maxRootSeq, parseInt(match[1], 10));
    }
  }
  if (maxRootSeq === 0 && roots.length > 0) {
    maxRootSeq = roots.length;
  }
  return `${rootPrefix}.${maxRootSeq + 1}`;
}

function getSubtreeHeight(
  categoryId: string,
  childrenMap: Map<string, FinancasCategoryItem[]>
): number {
  const children = childrenMap.get(categoryId) || [];
  if (children.length === 0) return 1;
  return 1 + Math.max(...children.map((ch) => getSubtreeHeight(ch.id, childrenMap)));
}

function collectDescendantIds(
  categoryId: string,
  childrenMap: Map<string, FinancasCategoryItem[]>
): Set<string> {
  const result = new Set<string>([categoryId]);
  const queue = [categoryId];
  while (queue.length > 0) {
    const curr = queue.shift()!;
    for (const ch of childrenMap.get(curr) || []) {
      if (!result.has(ch.id)) {
        result.add(ch.id);
        queue.push(ch.id);
      }
    }
  }
  return result;
}

export interface CategoryFormModalProps {
  open: boolean;
  workspaceId: string;
  categories: FinancasCategoryItem[];
  editingCategory: FinancasCategoryItem | null;
  initialParentId: string | null;
  initialType: "income" | "expense";
  onClose: () => void;
  onSaved: (keepOpen: boolean, message: string) => Promise<void> | void;
}

export const CategoryFormModal: React.FC<CategoryFormModalProps> = ({
  open,
  workspaceId,
  categories,
  editingCategory,
  initialParentId,
  initialType,
  onClose,
  onSaved,
}) => {
  const [categoryType, setCategoryType] = useState<"income" | "expense">(initialType);
  const [parentValue, setParentValue] = useState<string>(ROOT_PARENT_VALUE);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState(true);
  const [codeManuallyEdited, setCodeManuallyEdited] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const nameInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    if (editingCategory) {
      setCategoryType(editingCategory.category_type);
      setParentValue(editingCategory.parent_id || ROOT_PARENT_VALUE);
      setCode(editingCategory.code || "");
      setName(editingCategory.name || "");
      setDescription(editingCategory.description || "");
      setStatus(Boolean(editingCategory.status));
      setCodeManuallyEdited(true);
    } else {
      const parentObj = initialParentId
        ? categories.find((c) => c.id === initialParentId) || null
        : null;
      const nextType = parentObj ? parentObj.category_type : initialType;
      setCategoryType(nextType);
      setParentValue(parentObj ? parentObj.id : ROOT_PARENT_VALUE);
      setCode(suggestNextCategoryCode(categories, nextType, parentObj ? parentObj.id : null));
      setName("");
      setDescription("");
      setStatus(true);
      setCodeManuallyEdited(false);
    }
    const timer = window.setTimeout(() => {
      nameInputRef.current?.focus();
    }, 30);
    return () => window.clearTimeout(timer);
  }, [open, editingCategory?.id, initialParentId, initialType]);

  const childrenMap = useMemo(() => {
    const map = new Map<string, FinancasCategoryItem[]>();
    for (const c of categories) {
      if (c.parent_id) {
        const list = map.get(c.parent_id) || [];
        list.push(c);
        map.set(c.parent_id, list);
      }
    }
    return map;
  }, [categories]);

  const parentOptions: SearchableOption[] = useMemo(() => {
    const blockedIds = editingCategory
      ? collectDescendantIds(editingCategory.id, childrenMap)
      : new Set<string>();
    const movingHeight = editingCategory
      ? getSubtreeHeight(editingCategory.id, childrenMap)
      : 1;

    const validParents = categories.filter((c) => {
      if (c.category_type !== categoryType) return false;
      if (blockedIds.has(c.id)) return false;
      if (c.entries_count > 0) return false;
      return c.level + movingHeight <= 3;
    });

    return [
      {
        value: ROOT_PARENT_VALUE,
        label: "Raiz (Nível 1 — Grupo Principal)",
        subtitle: "Categoria agrupadora de topo",
      },
      ...validParents.map((p) => ({
        value: p.id,
        label: `${p.level > 1 ? "— " : ""}${p.code} · ${p.name}`,
        subtitle: p.level === 1 ? "Grupo (Nível 1)" : "Subgrupo (Nível 2)",
      })),
    ];
  }, [categories, categoryType, childrenMap, editingCategory]);

  const typeDisabled = Boolean(
    parentValue !== ROOT_PARENT_VALUE ||
      (editingCategory &&
        (editingCategory.subcategories_count > 0 || editingCategory.entries_count > 0))
  );

  const handleParentChange = (nextVal: string) => {
    const resolved = nextVal || ROOT_PARENT_VALUE;
    setParentValue(resolved);
    if (!editingCategory && !codeManuallyEdited) {
      const nextParentId = resolved === ROOT_PARENT_VALUE ? null : resolved;
      setCode(suggestNextCategoryCode(categories, categoryType, nextParentId));
    }
  };

  const handleTypeChange = (nextVal: string) => {
    const nextType: "income" | "expense" = nextVal === "income" ? "income" : "expense";
    setCategoryType(nextType);
    setParentValue(ROOT_PARENT_VALUE);
    if (!editingCategory && !codeManuallyEdited) {
      setCode(suggestNextCategoryCode(categories, nextType, null));
    }
  };

  const handleSubmit = async (keepOpen: boolean) => {
    if (!workspaceId || !code.trim() || !name.trim()) {
      setErrorMsg("Informe código e nome da categoria.");
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    const resolvedParentId = parentValue === ROOT_PARENT_VALUE ? null : parentValue;

    try {
      const payload = {
        code: code.trim(),
        name: name.trim(),
        category_type: categoryType,
        parent_id: resolvedParentId,
        status,
        description: description.trim() || null,
      };

      if (editingCategory) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${workspaceId}/financas/categories/${editingCategory.id}`,
          payload
        );
        await onSaved(false, `Categoria "${payload.code} - ${payload.name}" atualizada.`);
      } else {
        const res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/financas/categories`,
          payload
        );
        const created = res.data as FinancasCategoryItem | undefined;
        await onSaved(
          keepOpen,
          `Categoria "${payload.code} - ${payload.name}" criada com sucesso.`
        );
        if (keepOpen) {
          const updatedList = created ? [...categories, created] : categories;
          setName("");
          setDescription("");
          setCodeManuallyEdited(false);
          setCode(suggestNextCategoryCode(updatedList, categoryType, resolvedParentId));
          window.setTimeout(() => {
            nameInputRef.current?.focus();
          }, 30);
        }
      }
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.detail || "Não foi possível salvar a categoria.");
    } finally {
      setSubmitting(false);
    }
  };

  const selectedParent =
    parentValue !== ROOT_PARENT_VALUE
      ? categories.find((c) => c.id === parentValue) || null
      : null;
  const targetLevel = selectedParent ? selectedParent.level + 1 : 1;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="md"
      icon={
        editingCategory ? (
          <IconFolders className="h-4 w-4" />
        ) : (
          <IconFolderPlus className="h-4 w-4" />
        )
      }
      title={editingCategory ? "Editar Categoria Financeira" : "Nova Categoria Financeira"}
      subtitle={
        selectedParent
          ? `Será vinculada em ${selectedParent.code} · ${selectedParent.name} (Nível ${targetLevel})`
          : "Grupo principal na raiz (Nível 1)"
      }
      footer={
        <>
          <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={submitting}>
            Cancelar
          </Button>
          {!editingCategory && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={submitting}
              onClick={() => handleSubmit(true)}
            >
              Criar e adicionar outra
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            disabled={submitting}
            onClick={() => handleSubmit(false)}
          >
            {submitting ? "Salvando..." : "Salvar"}
          </Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleSubmit(false);
        }}
        className="space-y-4"
      >
        {errorMsg && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            {errorMsg}
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Natureza</label>
            <SearchableSelect
              options={TYPE_OPTIONS}
              value={categoryType}
              onChange={handleTypeChange}
              clearable={false}
              disabled={typeDisabled}
              placeholder="Selecione a natureza"
            />
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Código</label>
            <ClearableInput
              value={code}
              onChange={(e) => {
                setCode(e.target.value);
                setCodeManuallyEdited(true);
              }}
              onClear={() => {
                setCode("");
                setCodeManuallyEdited(true);
              }}
              placeholder="Ex.: 2.2.01.01"
              required
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-medium text-foreground">Categoria Pai (Hierarquia)</label>
          <SearchableSelect
            options={parentOptions}
            value={parentValue}
            onChange={handleParentChange}
            clearable={false}
            placeholder="Selecione o grupo ou subgrupo pai"
            searchPlaceholder="Filtrar grupo ou subgrupo..."
          />
        </div>

        <div className="space-y-1.5">
          <label htmlFor="category-name-input" className="text-xs font-medium text-foreground">
            Nome da categoria
          </label>
          <ClearableInput
            id="category-name-input"
            ref={nameInputRef}
            value={name}
            onChange={(e) => setName(e.target.value)}
            onClear={() => setName("")}
            placeholder="Ex.: Energia Elétrica, Salários Mensais, Mensalidades..."
            required
          />
        </div>

        <div className="space-y-1.5">
          <label htmlFor="category-desc-input" className="text-xs font-medium text-foreground">
            Descrição opcional
          </label>
          <ClearableInput
            id="category-desc-input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            onClear={() => setDescription("")}
            placeholder="Breve orientação de uso nos lançamentos"
          />
        </div>

        <div className="pt-1">
          <Switch
            checked={status}
            onCheckedChange={setStatus}
            label="Categoria ativa"
            description="Categorias inativas ficam ocultas para novos lançamentos."
          />
        </div>
      </form>
    </Modal>
  );
};
