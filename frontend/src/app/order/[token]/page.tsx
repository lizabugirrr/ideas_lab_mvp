"use client";

import { use, useEffect, useState } from "react";
import { OrderStatusBadge } from "@/components/OrderStatus";
import { Card, ErrorBox, Spinner } from "@/components/ui";
import { api, money } from "@/lib/api";
import type { Order } from "@/lib/types";

export default function OrderPage({ params }: PageProps<"/order/[token]">) {
  const { token } = use(params);
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const loadOrder = () => api.orderByToken(token).then(setOrder).catch((e) => setError(e.message));
    loadOrder();
    const t = setInterval(loadOrder, 30_000); // статус оновлює оператор
    return () => clearInterval(t);
  }, [token]);

  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!order) return <Spinner />;
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <Card
        title={`Замовлення №${order.id}`}
        actions={<OrderStatusBadge status={order.status} label={order.status_label} />}
      >
        <table className="w-full text-sm">
          <tbody className="divide-y divide-slate-100">
            {order.items.map((i) => (
              <tr key={i.id}>
                <td className="py-1.5">{i.filename}</td>
                <td className="py-1.5 text-slate-500">{i.material_label}</td>
                <td className="py-1.5 text-right">{i.quantity} шт</td>
                <td className="py-1.5 text-right">{i.price ? money(i.price.total) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-3 flex justify-between border-t border-slate-100 pt-3 font-semibold">
          <span>Разом</span>
          <span>{money(order.quote.total, order.quote.currency)}</span>
        </div>
      </Card>
      <Card title="Повідомлення від майстерні">
        {!order.feedback.length && <p className="text-sm text-slate-500">Поки немає — оператор перевіряє замовлення.</p>}
        <ul className="space-y-2">
          {order.feedback.map((f, i) => (
            <li key={i} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
              <div className="text-xs text-slate-500">{new Date(f.at).toLocaleString("uk-UA")}</div>
              {f.text}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
