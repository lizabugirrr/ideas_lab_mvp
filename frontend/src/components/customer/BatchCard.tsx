"use client";

import { useState } from "react";
import type { Batch, QuoteItem, Suggestion } from "@/lib/types";
import { money, pct } from "@/lib/api";
import { SheetView } from "../SheetView";
import { Badge, Button } from "../ui";

const STATUS: Record<Batch["status"], { color: "green" | "red" | "amber" | "blue"; label: string }> = {
  ok: { color: "green", label: "є на складі" },
  insufficient: { color: "red", label: "не вистачає металу" },
  preorder: { color: "blue", label: "передзамовлення" },
  too_large: { color: "red", label: "не вміщується" },
};

type Props = {
  batch: Batch;
  items: QuoteItem[];
  colors: Record<string, string>;
  currency: string;
  onSwitch: (s: Suggestion) => void;
  onPreorder: () => void;
};

/** Партія — усі позиції з однаковим металом і товщиною, розкладені на спільних листах. */
export function BatchCard({ batch, items, colors, currency, onSwitch, onPreorder }: Props) {
  const [open, setOpen] = useState<number | null>(0);
  const outlines = Object.fromEntries(items.map((i) => [i.id, i.outline]));
  const st = STATUS[batch.status];
  return (
    <div className="rounded-lg border border-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-3 py-2">
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-slate-800">{batch.label}</div>
          <div className="text-xs text-slate-500">
            {batch.sheets.length} лист(ів) · використання металу {pct(batch.utilization)} · {batch.consumed_m2} м²
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Badge color={st.color}>{st.label}</Badge>
          <span className="text-sm font-semibold text-slate-900">{money(batch.price, currency)}</span>
        </div>
      </div>

      {(batch.status === "insufficient" || batch.status === "too_large") && (
        <div className="space-y-2 border-b border-slate-100 bg-red-50/50 px-3 py-2 text-sm">
          <p className="text-red-800">
            {batch.status === "too_large"
              ? "Деталь більша за найбільший лист цього металу."
              : `На складі не вистачає листів: не вміщується ${Object.values(batch.missing).reduce((a, b) => a + b, 0)} шт.`}
          </p>
          {batch.suggestions.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {batch.suggestions.map((s) => (
                <Button key={`${s.material_id}-${s.thickness}`} size="sm" onClick={() => onSwitch(s)} title={s.reason}>
                  Замінити на {s.label} <span className="text-slate-400">({s.stock_m2} м²)</span>
                </Button>
              ))}
            </div>
          )}
          {batch.status === "insufficient" && (
            <Button size="sm" variant="primary" onClick={onPreorder}>
              Оформити передзамовлення — майстерня закупить метал
            </Button>
          )}
        </div>
      )}

      <div className="flex flex-wrap gap-1.5 px-3 pt-2">
        {batch.sheets.map((s, i) => (
          <button
            key={String(s.sheet_id)}
            type="button"
            onClick={() => setOpen(open === i ? null : i)}
            className={`rounded-md px-2 py-0.5 text-xs ring-1 ring-inset ${
              open === i ? "bg-slate-800 text-white ring-slate-800" : "bg-white text-slate-600 ring-slate-300"
            }`}
          >
            {s.label} · {s.placements.length} дет.
          </button>
        ))}
      </div>
      {open !== null && batch.sheets[open] && (
        <div className="p-3">
          <SheetView
            bbox={batch.sheets[open].bbox}
            outline={batch.sheets[open].outline}
            remnant={batch.sheets[open].remnant}
            placements={batch.sheets[open].placements}
            outlines={outlines}
            colors={colors}
            className="max-h-72 border border-slate-100"
          />
          <p className="mt-1 text-[11px] text-slate-500">
            Зеленим — що лишиться від листа.
            {batch.search.evaluations > 1 &&
              ` Розкладку підібрав генетичний алгоритм: перевірено ${batch.search.evaluations} варіантів за ${batch.search.elapsed_s} с.`}
          </p>
        </div>
      )}
    </div>
  );
}
