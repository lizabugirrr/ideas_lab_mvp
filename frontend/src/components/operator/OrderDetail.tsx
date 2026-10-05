"use client";

import { useState } from "react";
import { DrawingView } from "../DrawingView";
import { IssueList } from "../IssueList";
import { OrderStatusBadge } from "../OrderStatus";
import { SheetView, colorMap } from "../SheetView";
import { Badge, Button, Card, ErrorBox, Spinner, inputCls } from "../ui";
import { api, money, pct } from "@/lib/api";
import type { Order, Plan } from "@/lib/types";

export function OrderDetail({ order, onChange }: { order: Order; onChange: (o: Order) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");

  const act = async (name: string, fn: () => Promise<Order>) => {
    setBusy(name);
    setError(null);
    try {
      onChange(await fn());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const plannable = ["new", "needs_changes", "awaiting_material"].includes(order.status);
  const plan = order.plan_preview ?? order.plan;
  const colors = colorMap(order.items.map((i) => i.id));

  return (
    <div className="space-y-4">
      <Card
        title={`Замовлення №${order.id} · ${order.customer_name}`}
        actions={<OrderStatusBadge status={order.status} label={order.status_label} />}
      >
        <div className="mb-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-600">
          <span>Контакт: <b className="text-slate-900">{order.contact}</b></span>
          <span>Створено: {new Date(order.created_at).toLocaleString("uk-UA")}</span>
          <span>Сума: <b className="text-slate-900">{money(order.quote.total, order.quote.currency)}</b></span>
          {order.preorder && <Badge color="amber">передзамовлення</Badge>}
        </div>
        {order.comment && <p className="mb-3 rounded-lg bg-slate-50 px-3 py-2 text-sm">💬 {order.comment}</p>}
        <div className="-mx-4 overflow-x-auto px-4">
          <table className="w-full min-w-[420px] text-sm">
            <thead className="text-left text-xs text-slate-500">
              <tr>
                <th className="py-1 pr-3 font-medium">Креслення</th>
                <th className="py-1 pr-3 font-medium">Метал</th>
                <th className="py-1 text-right font-medium">К-сть</th>
                <th className="py-1 text-right font-medium">Сума</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {order.items.map((i) => (
                <tr key={i.id} className="align-top">
                  <td className="py-1.5 pr-3">
                    <span className="mr-1.5 inline-block h-2.5 w-2.5 rounded-sm" style={{ background: colors[i.id] }} />
                    {i.drawing_id ? (
                      <a className="text-blue-700 underline" href={api.dxfUrl(i.drawing_id)}>{i.filename}</a>
                    ) : (
                      i.filename
                    )}
                    {i.warnings.map((w) => (
                      <div key={w} className="text-xs text-amber-700">{w}</div>
                    ))}
                  </td>
                  <td className="py-1.5 pr-3 text-slate-600">{i.material_label}</td>
                  <td className="py-1.5 text-right">{i.quantity}</td>
                  <td className="py-1.5 text-right">{i.price ? money(i.price.total) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {order.drawings && (
        <Card title="Креслення">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {Object.values(order.drawings).map((d) => (
              <div key={d.id} className="space-y-2">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium">{d.filename}</span>
                  {d.fixes_applied > 0 && <Badge color="blue">автовиправлень: {d.fixes_applied}</Badge>}
                </div>
                <DrawingView analysis={d.analysis} legend={false} className="h-56 border border-slate-100" />
                <IssueList issues={d.analysis.issues} />
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card
        title="План порізки"
        actions={
          plannable && (
            <div className="flex gap-2">
              <Button size="sm" disabled={!!busy} onClick={() => act("plan", () => api.operator.plan(order.id))}>
                {busy === "plan" && <Spinner />}
                {order.plan_preview ? "Перебудувати" : "Побудувати план"}
              </Button>
              <Button
                size="sm"
                variant="primary"
                disabled={!!busy || !order.plan_preview?.complete}
                onClick={() => act("start", () => api.operator.start(order.id))}
                title="Списати метал: зберегти залишки листів і перевести в роботу"
              >
                {busy === "start" && <Spinner />}В роботу
              </Button>
            </div>
          )
        }
      >
        {plan ? (
          <PlanView plan={plan} colors={colors} committed={!order.plan_preview} />
        ) : (
          <p className="text-sm text-slate-500">
            План ще не будувався. Він розкладе деталі на поточних листах складу (спершу залишки).
          </p>
        )}
      </Card>

      <Card title="Відгук замовнику">
        {order.feedback.length > 0 && (
          <ul className="mb-3 space-y-1.5">
            {order.feedback.map((f, i) => (
              <li key={i} className="rounded-lg bg-slate-50 px-3 py-1.5 text-sm">
                <span className="mr-2 text-xs text-slate-500">{new Date(f.at).toLocaleString("uk-UA")}</span>
                {f.text}
              </li>
            ))}
          </ul>
        )}
        <textarea
          className={inputCls}
          rows={2}
          placeholder="Напр.: отвір Ø2 замалий для 4 мм — збільште до 4 мм або підтвердьте свердління"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="mt-2 flex flex-wrap gap-2">
          <Button size="sm" disabled={!text.trim() || !!busy}
            onClick={() => act("fb", () => api.operator.feedback(order.id, text, null)).then(() => setText(""))}>
            Надіслати
          </Button>
          <Button size="sm" disabled={!text.trim() || !!busy}
            onClick={() => act("fb", () => api.operator.feedback(order.id, text, "needs_changes")).then(() => setText(""))}>
            Надіслати й попросити правки
          </Button>
          <span className="flex-1" />
          {order.status === "in_progress" && (
            <Button size="sm" variant="primary" disabled={!!busy} onClick={() => act("done", () => api.operator.status(order.id, "done"))}>
              Готово
            </Button>
          )}
          {!["done", "cancelled", "in_progress"].includes(order.status) && (
            <Button size="sm" variant="danger" disabled={!!busy} onClick={() => act("cancel", () => api.operator.status(order.id, "cancelled"))}>
              Скасувати
            </Button>
          )}
        </div>
      </Card>
      {error && <ErrorBox>{error}</ErrorBox>}
    </div>
  );
}

function PlanView({ plan, colors, committed }: { plan: Plan; colors: Record<string, string>; committed: boolean }) {
  return (
    <div className="space-y-4">
      <p className="text-sm">
        {committed ? (
          <Badge color="green">план виконується — залишки листів збережено</Badge>
        ) : plan.complete ? (
          <Badge color="green">усе вміщується на склад</Badge>
        ) : (
          <Badge color="red">не вистачає металу — додайте листи на склад</Badge>
        )}
      </p>
      {plan.batches.map((b) => (
        <div key={b.label} className="space-y-2">
          <div className="flex justify-between text-sm">
            <span className="font-medium">{b.label}</span>
            <span className="text-slate-500">використання {pct(b.utilization)}</span>
          </div>
          {Object.keys(b.missing).length > 0 && (
            <p className="text-xs text-red-700">
              Не вмістилось: {Object.values(b.missing).reduce((a, c) => a + c, 0)} шт.
            </p>
          )}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {b.sheets.map((s) => (
              <figure key={String(s.sheet_id)} className="rounded-lg border border-slate-200 p-2">
                <SheetView bbox={s.bbox} outline={s.outline} remnant={s.remnant} placements={s.placements}
                  outlines={b.outlines} colors={colors} />
                <figcaption className="mt-1 flex justify-between text-xs text-slate-600">
                  <span>{s.label}</span>
                  <span>{s.placements.length} дет. · {pct(s.utilization)}</span>
                </figcaption>
              </figure>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
