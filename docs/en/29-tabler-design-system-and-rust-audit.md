# 29. Canonical Design System (Tabler Standard) & Rust Static Audit (`sf audit-design`)

> **Single Source of Visual Truth:** `DESIGN.md` + `/:workspace/design-system` (`DesignSystemView.tsx`)  
> **Native Static Auditor:** `./tools/sf-cli/target/release/sf audit-design` (`< 5ms` execution)  
> **Tenant White-Labeling:** `/:workspace/empresa` and `/:workspace/temas`

---

## 1. Core Design System Rules (`DESIGN.md`)

1. **Unboxed Page Headers (`<PageHeader />` and `<ListingHeader />`):** Clean bottom border (`border-b border-border pb-4`), never wrapped inside a top `<Card>`.
2. **Standardized Data Grids (`<ListingFilters />` + `<DataTableCard />` + `<ColumnSelector />`):** Subtle zebra striping, row hover highlight, `<IconBolt />` action column header, `28x28` Kebab `<ActionMenu />`, and `28x28` per-user persisted `<ColumnSelector />`.
3. **Canonical Inputs:** `<ClearableInput />`, `<MaskedInput />` (`DD/MM/YYYY`), `<SearchableSelect />`, and `<Switch />`.
4. **No Decorative Badges:** Badges are forbidden in sidebars, headers, tabs, and selects; use them strictly inside table status cells.
5. **Deterministic Rust Audit (`sf audit-design`):** Enforced automatically in `< 5ms` as Step 0 of `python3 tools/scripts/verify.py`.
