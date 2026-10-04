"use client";

import { useEffect, useMemo, useState } from "react";
import { SheetView } from "../SheetView";
import { Badge, Button, Card, ErrorBox, Field, inputCls } from "../ui";
import { api } from "@/lib/api";
import type { Catalog, StockSheet } from "@/lib/types";

export function StockPanel({ catalog }: { catalog: Catalog }) {
  const [sheets, setSheets] = useState<StockSheet[]>([]);
  const [showInactive, setShowInactive] = useState(false);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const materials = useMemo(() => catalog.categories.flatMap((c) => c.materials), [catalog]);
  const [form, setForm] = useState({ material_id: materials[0]?.id ?? "", thickness: 0, width: 3000, height: 1500, count: 1, note: "" });
  const mat = materials.find((m) => m.id === form.material_id);

  const reload = () => api.operator.sheets(showInactive).then(setSheets).catch((e) => setError(e.message));
  useEffect(() => {
    reload();
  }, [showInactive]); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => {
    const g = new Map<string, StockSheet[]>();
    for (const s of sheets) {
      if (filter && s.material_id !== filter) continue;
      const k = `${s.material} · ${s.thickness} мм`;
      g.set(k, [...(g.get(k) ?? []), s]);
    }
    return [...g.entries()];
  }, [sheets, filter]);

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
      <Card title="Додати листи">
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            setError(null);
            try {
              await api.operator.addSheets({ ...form, thickness: form.thickness || (mat?.thicknesses[0]?.thickness ?? 0) });
              await reload();
            } catch (err) {
              setError(err instanceof Error ? err.message : String(err));
            }
          }}
        >
          <Field label="Метал">
            <select className={inputCls} value={form.material_id}
              onChange={(e) => setForm({ ...form, material_id: e.target.value, thickness: 0 })}>
              {catalog.categories.map((c) => (
                <optgroup key={c.name} label={c.name}>
                  {c.materials.map((m) => <option key={m.id} value={m.id}>{m.grade} — {m.name}</option>)}
                </optgroup>
              ))}
            </select>
          </Field>
          <Field label="Товщина, мм">
            <select className={inputCls} value={form.thickness || mat?.thicknesses[0]?.thickness}
              onChange={(e) => setForm({ ...form, thickness: Number(e.target.value) })}>
              {mat?.thicknesses.map((t) => <option key={t.thickness} value={t.thickness}>{t.thickness}</option>)}
            </select>
          </Field>
          <div className="flex flex-wrap gap-1.5">
            {mat?.sheet_sizes.map(([w, h]) => (
              <Button key={`${w}x${h}`} size="sm" onClick={() => setForm({ ...form, width: w, height: h })}>
                {w}×{h}
              </Button>
            ))}
          </div>
          <div className="grid grid-cols-3 gap-2">
            <Field label="Ширина">
              <input type="number" className={inputCls} value={form.width} onChange={(e) => setForm({ ...form, width: Number(e.target.value) })} />
            </Field>
            <Field label="Висота">
              <input type="number" className={inputCls} value={form.height} onChange={(e) => setForm({ ...form, height: Number(e.target.value) })} />
            </Field>
            <Field label="Шт">
              <input type="number" min={1} className={inputCls} value={form.count} onChange={(e) => setForm({ ...form, count: Number(e.target.value) })} />
            </Field>
          </div>
          <Field label="Примітка">
            <input className={inputCls} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="постачальник, партія…" />
          </Field>
          <Button type="submit" variant="primary">Додати на склад</Button>
          {error && <ErrorBox>{error}</ErrorBox>}
        </form>
      </Card>

      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <select className={`${inputCls} w-auto!`} value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">Усі метали</option>
            {materials.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
            показати списані
          </label>
          <span className="text-sm text-slate-500">{sheets.filter((s) => s.status === "available").length} листів у наявності</span>
        </div>
        {!groups.length && <p className="text-sm text-slate-500">Склад порожній.</p>}
        {groups.map(([label, list]) => (
          <Card key={label} title={`${label} — ${list.length} шт · ${list.reduce((a, s) => a + s.area_m2, 0).toFixed(2)} м²`}>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {list.map((s) => (
                <div key={s.id} className={`rounded-lg border border-slate-200 p-2 ${s.status !== "available" ? "opacity-50" : ""}`}>
                  <SheetView bbox={[0, 0, s.width, s.height]} outline={s.outline} frame={[s.width, s.height]} />
                  <div className="mt-1.5 flex items-start justify-between gap-2 text-xs">
                    <div className="space-y-0.5 text-slate-600">
                      <div className="font-medium text-slate-900">#{s.id} · {s.width}×{s.height}</div>
                      <div>лишилось {s.area_m2} м² · використано {s.used_pct}%</div>
                      {s.note && <div className="truncate text-slate-400" title={s.note}>{s.note}</div>}
                    </div>
                    {s.status === "available" ? (
                      <Button size="sm" variant="ghost"
                        onClick={() => confirm(`Списати лист #${s.id}?`) && api.operator.removeSheet(s.id).then(reload)}>
                        Списати
                      </Button>
                    ) : (
                      <Badge>{s.status === "used" ? "використано" : "списано"}</Badge>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
