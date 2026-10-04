"use client";

import { useMemo, useState } from "react";
import type { Catalog } from "@/lib/types";
import { Button, Field, inputCls } from "../ui";

type Props = {
  catalog: Catalog;
  holeSizes: number[];
  onAdd: (materialId: string, thickness: number, quantity: number) => void;
};

/** Вибір металу без довгого списку: тип металу → марка → товщина (з наявністю на складі). */
export function MaterialPicker({ catalog, holeSizes, onAdd }: Props) {
  const [category, setCategory] = useState(catalog.categories[0]?.name ?? "");
  const materials = useMemo(
    () => catalog.categories.find((c) => c.name === category)?.materials ?? [],
    [catalog, category],
  );
  const [materialId, setMaterialId] = useState(materials[0]?.id ?? "");
  const material = materials.find((m) => m.id === materialId) ?? materials[0];
  const [thickness, setThickness] = useState<number | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [onlyInStock, setOnlyInStock] = useState(false);

  const thicknesses = (material?.thicknesses ?? []).filter((t) => !onlyInStock || t.sheets > 0);
  const chosen = material?.thicknesses.find((t) => t.thickness === thickness);
  const smallHoles = thickness ? holeSizes.filter((h) => h < thickness).length : 0;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {catalog.categories.map((c) => {
          const inStock = c.materials.some((m) => m.thicknesses.some((t) => t.sheets > 0));
          return (
            <button
              key={c.name}
              type="button"
              onClick={() => {
                setCategory(c.name);
                setMaterialId(c.materials[0]?.id ?? "");
                setThickness(null);
              }}
              className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset transition-colors ${
                c.name === category
                  ? "bg-slate-900 text-white ring-slate-900"
                  : "bg-white text-slate-700 ring-slate-300 hover:bg-slate-50"
              }`}
            >
              {c.name}
              {!inStock && <span className="ml-1 opacity-60">· під замовлення</span>}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto]">
        <Field label="Марка">
          <select
            className={inputCls}
            value={material?.id ?? ""}
            onChange={(e) => {
              setMaterialId(e.target.value);
              setThickness(null);
            }}
          >
            {materials.map((m) => (
              <option key={m.id} value={m.id}>
                {m.grade} — {m.name}
              </option>
            ))}
          </select>
        </Field>
        <label className="flex items-end gap-2 pb-2 text-xs text-slate-600">
          <input type="checkbox" checked={onlyInStock} onChange={(e) => setOnlyInStock(e.target.checked)} />
          лише в наявності
        </label>
      </div>

      <Field label="Товщина, мм">
        <div className="flex flex-wrap gap-1.5">
          {thicknesses.map((t) => (
            <button
              key={t.thickness}
              type="button"
              onClick={() => setThickness(t.thickness)}
              title={t.sheets ? `На складі: ${t.sheets} лист(ів), ${t.stock_m2} м²` : "Немає на складі — можливе передзамовлення"}
              className={`min-w-14 rounded-lg px-2.5 py-1.5 text-sm ring-1 ring-inset transition-colors ${
                t.thickness === thickness
                  ? "bg-blue-600 text-white ring-blue-600"
                  : t.sheets
                    ? "bg-white text-slate-800 ring-slate-300 hover:bg-slate-50"
                    : "bg-slate-50 text-slate-400 ring-slate-200 hover:bg-slate-100"
              }`}
            >
              {t.thickness}
              <span
                className={`ml-1 inline-block h-1.5 w-1.5 rounded-full align-middle ${t.sheets ? "bg-emerald-500" : "bg-slate-300"}`}
              />
            </button>
          ))}
          {!thicknesses.length && <span className="text-sm text-slate-500">Немає товщин у наявності</span>}
        </div>
      </Field>

      {chosen && (
        <p className={`text-xs ${chosen.sheets ? "text-emerald-700" : "text-amber-700"}`}>
          {chosen.sheets
            ? `Є на складі: ${chosen.sheets} лист(ів), ${chosen.stock_m2} м²`
            : "Цього металу зараз немає — можна оформити передзамовлення або обрати інший"}
        </p>
      )}
      {smallHoles > 0 && (
        <p className="text-xs text-amber-700">
          {smallHoles} отв. менші за товщину {thickness} мм — лазер може їх не прорізати чисто.
        </p>
      )}

      <div className="flex items-end gap-3">
        <Field label="Кількість, шт">
          <input
            type="number"
            min={1}
            max={10000}
            className={`${inputCls} w-28!`}
            value={quantity}
            onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))}
          />
        </Field>
        <Button
          variant="primary"
          disabled={!material || thickness === null}
          onClick={() => material && thickness !== null && onAdd(material.id, thickness, quantity)}
        >
          Додати в кошик
        </Button>
      </div>
    </div>
  );
}
