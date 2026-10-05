"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { OrderStatusBadge } from "@/components/OrderStatus";
import { OrderDetail } from "@/components/operator/OrderDetail";
import { StockPanel } from "@/components/operator/StockPanel";
import { TokenGate } from "@/components/operator/TokenGate";
import { Card, ErrorBox, Spinner } from "@/components/ui";
import { ApiError, api, money } from "@/lib/api";
import type { Catalog, Order } from "@/lib/types";

export default function OperatorPage() {
  const [tab, setTab] = useState<"orders" | "stock">("orders");
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [selected, setSelected] = useState<Order | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [needToken, setNeedToken] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handle = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) setNeedToken(true);
    else setError(e instanceof Error ? e.message : String(e));
  };

  const reload = useCallback(() => {
    api.operator.orders().then((o) => {
      setOrders(o);
      setNeedToken(false);
    }).catch(handle);
  }, []);

  useEffect(() => {
    reload();
    api.catalog().then(setCatalog).catch(handle);
    const t = setInterval(reload, 20_000);
    return () => clearInterval(t);
  }, [reload]);

  // На вузькому екрані деталі під списком — прокручуємо до них
  const detailRef = useRef<HTMLDivElement>(null);
  const open = (id: number) =>
    api.operator
      .order(id)
      .then((o) => {
        setSelected(o);
        if (!window.matchMedia("(min-width: 1024px)").matches)
          requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: "smooth" }));
      })
      .catch(handle);

  if (needToken) return <TokenGate onDone={() => { setNeedToken(false); reload(); }} />;

  return (
    <div className="space-y-4">
      <div className="flex w-fit gap-1 rounded-lg bg-slate-200/60 p-1 text-sm font-medium">
        {(["orders", "stock"] as const).map((t) => (
          <button key={t} type="button" onClick={() => setTab(t)}
            className={`rounded-md px-4 py-1.5 pointer-coarse:py-2 ${tab === t ? "bg-white shadow-sm" : "text-slate-600"}`}>
            {t === "orders" ? "Замовлення" : "Склад листів"}
          </button>
        ))}
      </div>
      {error && <ErrorBox>{error}</ErrorBox>}

      {tab === "stock" ? (
        catalog ? <StockPanel catalog={catalog} /> : <Spinner />
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
          <Card title="Черга замовлень">
            {!orders && <Spinner />}
            {orders && !orders.length && <p className="text-sm text-slate-500">Замовлень ще немає.</p>}
            <ul className="-mx-2 space-y-1">
              {orders?.map((o) => (
                <li key={o.id}>
                  <button type="button" onClick={() => open(o.id)}
                    className={`w-full rounded-lg px-2 py-2 text-left text-sm ${selected?.id === o.id ? "bg-slate-100" : "hover:bg-slate-50"}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">№{o.id} · {o.customer_name}</span>
                      <OrderStatusBadge status={o.status} label={o.status_label} />
                    </div>
                    <div className="mt-0.5 flex justify-between text-xs text-slate-500">
                      <span>{o.items.length} поз. · {new Date(o.created_at).toLocaleDateString("uk-UA")}</span>
                      <span>{money(o.quote.total, o.quote.currency)}</span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <div ref={detailRef} className="min-w-0 scroll-mt-4">
            {selected ? (
              <OrderDetail order={selected} onChange={(o) => { setSelected(o); reload(); }} />
            ) : (
              <Card><p className="py-12 text-center text-sm text-slate-500">Оберіть замовлення зі списку.</p></Card>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
