"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DrawingView } from "@/components/DrawingView";
import { IssueList } from "@/components/IssueList";
import { colorMap } from "@/components/SheetView";
import { BatchCard } from "@/components/customer/BatchCard";
import { Checkout } from "@/components/customer/Checkout";
import { MaterialPicker } from "@/components/customer/MaterialPicker";
import { Uploader } from "@/components/customer/Uploader";
import { Badge, Button, Card, ErrorBox, Spinner, inputCls } from "@/components/ui";
import { api, money } from "@/lib/api";
import { load, save } from "@/lib/storage";
import type { CartItem, Catalog, Drawing, Order, Quote, Suggestion } from "@/lib/types";

const K_DRAWINGS = "laser.drawings";
const K_CART = "laser.cart";
const K_PREORDER = "laser.preorder";

export default function CustomerPage() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [drawings, setDrawings] = useState<Drawing[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [selectedIssue, setSelectedIssue] = useState<string | null>(null);
  const [cart, setCart] = useState<CartItem[]>([]);
  const [preorder, setPreorder] = useState(false);
  const [quoteState, setQuote] = useState<Quote | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [placed, setPlaced] = useState<Order | null>(null);
  const [restored, setRestored] = useState(false);

  // Відновлюємо сесію замовника з браузера
  useEffect(() => {
    api.catalog().then(setCatalog).catch((e) => setError(e.message));
    const ids = load<string[]>(K_DRAWINGS, []);
    Promise.all(ids.map((id) => api.drawing(id).catch(() => null))).then((ds) => {
      const ok = ds.filter((d): d is Drawing => d !== null);
      const known = new Set(ok.map((d) => d.id));
      setCart(load<CartItem[]>(K_CART, []).filter((i) => known.has(i.drawing_id)));
      setPreorder(load<boolean>(K_PREORDER, false));
      setDrawings(ok);
      setActiveId(ok[0]?.id ?? null);
      setRestored(true);
    });
  }, []);

  useEffect(() => {
    if (!restored) return;
    save(K_DRAWINGS, drawings.map((d) => d.id));
    save(K_CART, cart);
    save(K_PREORDER, preorder);
  }, [drawings, cart, preorder, restored]);

  // Перерахунок ціни й розкладки при кожній зміні кошика
  const reqId = useRef(0);
  const drawingsVersion = drawings.map((d) => `${d.id}:${d.fixes_applied}:${d.open_errors}`).join();
  useEffect(() => {
    if (!restored || !cart.length) return;
    const id = ++reqId.current;
    const t = setTimeout(() => {
      setQuoting(true);
      api
        .quote(cart, preorder)
        .then((q) => id === reqId.current && setQuote(q))
        .catch((e) => id === reqId.current && setError(e.message))
        .finally(() => id === reqId.current && setQuoting(false));
    }, 350);
    return () => clearTimeout(t);
  }, [cart, preorder, drawingsVersion, restored]);

  const active = drawings.find((d) => d.id === activeId) ?? null;
  const quote = cart.length ? quoteState : null;

  const upload = useCallback(async (files: File[]) => {
    setUploading(true);
    setError(null);
    for (const f of files) {
      try {
        const d = await api.uploadDrawing(f);
        setDrawings((ds) => [...ds, d]);
        setActiveId(d.id);
        setSelectedIssue(null);
      } catch (e) {
        setError(`${f.name}: ${e instanceof Error ? e.message : e}`);
      }
    }
    setUploading(false);
  }, []);

  const replaceDrawing = (d: Drawing) => setDrawings((ds) => ds.map((x) => (x.id === d.id ? d : x)));

  const run = async (fn: () => Promise<Drawing>) => {
    setBusy(true);
    setError(null);
    try {
      replaceDrawing(await fn());
      setSelectedIssue(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const addToCart = (materialId: string, thickness: number, quantity: number) => {
    if (!active) return;
    setCart((c) => {
      const same = c.find(
        (i) => i.drawing_id === active.id && i.material_id === materialId && i.thickness === thickness,
      );
      if (same) return c.map((i) => (i === same ? { ...i, quantity: i.quantity + quantity } : i));
      return [
        ...c,
        { id: crypto.randomUUID(), drawing_id: active.id, filename: active.filename, material_id: materialId, thickness, quantity },
      ];
    });
  };

  const switchBatch = (batchItems: string[], s: Suggestion) =>
    setCart((c) =>
      c.map((i) => (batchItems.includes(i.id) ? { ...i, material_id: s.material_id, thickness: s.thickness } : i)),
    );

  const removeDrawing = (id: string) => {
    setDrawings((ds) => ds.filter((d) => d.id !== id));
    setCart((c) => c.filter((i) => i.drawing_id !== id));
    if (activeId === id) setActiveId(null);
  };

  const colors = useMemo(() => colorMap(cart.map((i) => i.id)), [cart]);
  const qItems = useMemo(() => Object.fromEntries((quote?.items ?? []).map((i) => [i.id, i])), [quote]);

  if (placed) {
    return (
      <div className="mx-auto max-w-xl">
        <Card title={`Замовлення №${placed.id} прийнято`}>
          <div className="space-y-3 text-sm text-slate-700">
            <p>
              Статус: <Badge color="blue">{placed.status_label}</Badge>
            </p>
            <p>
              Сума: <b>{money(placed.quote.total, placed.quote.currency)}</b>
            </p>
            <p>Оператор перевірить замовлення й відповість тут — збережіть посилання:</p>
            <Link className="block break-all text-blue-700 underline" href={`/order/${placed.token}`}>
              {typeof window !== "undefined" ? window.location.origin : ""}/order/{placed.token}
            </Link>
            <Button onClick={() => setPlaced(null)}>Нове замовлення</Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-5 pb-20 xl:grid-cols-[260px_minmax(0,1fr)_440px] xl:pb-0">
      {/* 1. Креслення */}
      <div className="space-y-4">
        <Uploader onFiles={upload} busy={uploading} />
        <Card title="Ваші креслення">
          {!drawings.length && <p className="text-sm text-slate-500">Ще нічого не завантажено.</p>}
          <ul className="space-y-1">
            {drawings.map((d) => (
              <li key={d.id}>
                <button
                  type="button"
                  onClick={() => {
                    setActiveId(d.id);
                    setSelectedIssue(null);
                  }}
                  className={`flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-sm ${
                    d.id === activeId ? "bg-slate-100" : "hover:bg-slate-50"
                  }`}
                >
                  <span className="min-w-0 truncate">{d.filename}</span>
                  {d.open_errors ? <Badge color="red">{d.open_errors} пом.</Badge> : <Badge color="green">OK</Badge>}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {/* 2. Перегляд і перевірка */}
      <div className="min-w-0 space-y-4">
        {error && <ErrorBox>{error}</ErrorBox>}
        {active ? (
          <>
            <Card
              title={active.filename}
              actions={
                <div className="flex items-center gap-2">
                  {active.fixes_applied > 0 && (
                    <a className="text-xs text-blue-700 underline" href={api.dxfUrl(active.id)}>
                      Завантажити виправлений DXF
                    </a>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => removeDrawing(active.id)}>
                    Прибрати
                  </Button>
                </div>
              }
            >
              <DrawingView
                analysis={active.analysis}
                selected={selectedIssue}
                onSelect={setSelectedIssue}
                className="h-[300px] border border-slate-100 sm:h-[420px]"
              />
              <dl className="mt-3 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
                <Stat label="Габарит" value={`${active.analysis.size_mm[0]} × ${active.analysis.size_mm[1]} мм`} />
                <Stat label="Довжина різу" value={`${(active.analysis.cut_length_mm / 1000).toFixed(2)} м`} />
                <Stat label="Врізок" value={String(active.analysis.pierces)} />
                <Stat
                  label="Площа деталі"
                  value={active.analysis.outline_exact ? `${(active.analysis.net_area_mm2 / 1e4).toFixed(1)} см²` : "— (контур розімкнений)"}
                />
              </dl>
            </Card>
            <Card title="Перевірка креслення">
              <IssueList
                issues={active.analysis.issues}
                selected={selectedIssue}
                onSelect={setSelectedIssue}
                busy={busy}
                onFix={(ids) => run(() => api.fix(active.id, ids))}
                onIgnore={(ids, ignored) => run(() => api.ignore(active.id, ids, ignored))}
              />
              {active.analysis.issues.some((i) => i.ignored && i.level === "error") && (
                <p className="mt-2 text-xs text-slate-500">
                  Проігноровані помилки побачить оператор і перевірить креслення вручну.
                </p>
              )}
            </Card>
            <Card title="Метал і кількість">
              {catalog ? (
                <MaterialPicker catalog={catalog} holeSizes={active.analysis.hole_sizes_mm} onAdd={addToCart} />
              ) : (
                <Spinner />
              )}
              <p className="mt-3 text-xs text-slate-500">
                Ту саму деталь можна додати кілька разів — наприклад, з іншою товщиною.
              </p>
            </Card>
          </>
        ) : (
          <Card>
            <div className="py-16 text-center text-sm text-slate-500">
              Завантажте креслення DXF — ми одразу перевіримо його й покажемо ціну.
            </div>
          </Card>
        )}
      </div>

      {/* 3. Кошик */}
      <div id="cart" className="scroll-mt-4 space-y-4">
        <Card title="Кошик" actions={quoting ? <Spinner /> : null}>
          {!cart.length && <p className="text-sm text-slate-500">Кошик порожній.</p>}
          <ul className="space-y-2">
            {cart.map((item) => {
              const q = qItems[item.id];
              return (
                <li key={item.id} className="rounded-lg border border-slate-200 p-2.5">
                  <div className="flex items-start gap-2">
                    <span className="mt-1 h-3 w-3 shrink-0 rounded-sm" style={{ background: colors[item.id] }} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{item.filename}</div>
                      <div className="text-xs text-slate-500">{q?.material_label ?? `${item.material_id}, ${item.thickness} мм`}</div>
                    </div>
                    <input
                      type="number"
                      min={1}
                      aria-label="Кількість"
                      className={`${inputCls} w-20! shrink-0 py-1`}
                      value={item.quantity}
                      onChange={(e) => {
                        const v = Math.max(1, Number(e.target.value) || 1);
                        setCart((c) => c.map((i) => (i.id === item.id ? { ...i, quantity: v } : i)));
                      }}
                    />
                    <button
                      type="button"
                      aria-label="Видалити"
                      className="px-1 text-slate-400 hover:text-red-600"
                      onClick={() => setCart((c) => c.filter((i) => i.id !== item.id))}
                    >
                      ✕
                    </button>
                  </div>
                  {q?.price && (
                    <div className="mt-1.5 flex flex-wrap justify-between gap-x-3 pl-5 text-xs text-slate-600">
                      <span>
                        метал {money(q.price.metal)} · різ {q.price.cut_length_m} м {money(q.price.cutting)} · врізки{" "}
                        {q.price.pierces} {money(q.price.piercing)}
                      </span>
                      <span className="font-medium text-slate-900">
                        {money(q.price.unit)}/шт · {money(q.price.total)}
                      </span>
                    </div>
                  )}
                  {q?.errors.map((e) => (
                    <p key={e} className="mt-1 pl-5 text-xs text-red-700">{e}</p>
                  ))}
                  {q?.warnings.map((w) => (
                    <p key={w} className="mt-1 pl-5 text-xs text-amber-700">{w}</p>
                  ))}
                </li>
              );
            })}
          </ul>
        </Card>

        {quote && quote.batches.length > 0 && (
          <Card title="Розкладка на листах і ціна">
            <div className="space-y-3">
              {quote.batches.map((b) => (
                <BatchCard
                  key={`${b.material_id}-${b.thickness}`}
                  batch={b}
                  items={b.items.map((id) => qItems[id]).filter(Boolean)}
                  colors={colors}
                  currency={quote.currency}
                  onSwitch={(s) => switchBatch(b.items, s)}
                  onPreorder={() => setPreorder(true)}
                />
              ))}
              {preorder && (
                <label className="flex items-center gap-2 text-xs text-slate-600">
                  <input type="checkbox" checked={preorder} onChange={(e) => setPreorder(e.target.checked)} />
                  Передзамовлення: якщо металу немає, майстерня закупить листи (довше виконання)
                </label>
              )}
              <dl className="space-y-1 border-t border-slate-100 pt-3 text-sm">
                <Row label="Деталі та метал" value={money(quote.subtotal, quote.currency)} />
                <Row label="Підготовка замовлення" value={money(quote.setup_fee, quote.currency)} />
                {quote.min_order_applied && (
                  <p className="text-xs text-amber-700">Мінімальна сума замовлення — {money(quote.min_order, quote.currency)}</p>
                )}
                <Row label="Разом" value={money(quote.total, quote.currency)} strong />
              </dl>
            </div>
          </Card>
        )}

        {cart.length > 0 && (
          <Card title="Оформлення">
            {quote && !quote.can_order && (
              <ul className="mb-3 list-disc space-y-1 pl-5 text-xs text-red-700">
                {quote.blocking.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
            )}
            <Checkout
              disabled={!quote?.can_order || quoting}
              onSubmit={async (customer) => {
                const order = await api.createOrder(cart, preorder, customer);
                setPlaced(order);
                setCart([]);
                setPreorder(false);
              }}
            />
          </Card>
        )}
      </div>

      {/* На телефоні кошик далеко внизу — тримаємо підсумок під рукою */}
      {cart.length > 0 && (
        <a
          href="#cart"
          className="fixed inset-x-3 bottom-3 z-10 flex items-center justify-between gap-3 rounded-xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg xl:hidden"
          style={{ marginBottom: "env(safe-area-inset-bottom)" }}
        >
          <span>
            Кошик · {cart.length} поз.
            {quoting && <Spinner className="ml-2 border-slate-500 border-t-white align-middle" />}
          </span>
          <span className="font-semibold">{quote ? money(quote.total, quote.currency) : "…"} ↓</span>
        </a>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-slate-50 px-2.5 py-1.5">
      <dt className="text-[11px] text-slate-500">{label}</dt>
      <dd className="font-medium text-slate-800">{value}</dd>
    </div>
  );
}

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={`flex justify-between ${strong ? "text-base font-semibold text-slate-900" : "text-slate-600"}`}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
