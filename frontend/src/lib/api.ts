import type { CartItem, Catalog, Drawing, Order, Quote, StockSheet } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

const TOKEN_KEY = "laser.operatorToken";

export function getOperatorToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setOperatorToken(token: string) {
  try {
    localStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* приватний режим — токен живе лише до перезавантаження */
  }
}

async function request<T>(path: string, init: RequestInit = {}, operator = false): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (operator) {
    const token = getOperatorToken();
    if (token) headers.set("X-Operator-Token", token);
  }
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* не JSON */
    }
    throw new ApiError(detail || `Помилка ${res.status}`, res.status);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  catalog: () => request<Catalog>("/api/catalog"),

  uploadDrawing: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Drawing>("/api/drawings", { method: "POST", body: form });
  },
  drawing: (id: string) => request<Drawing>(`/api/drawings/${id}`),
  fix: (id: string, issueIds: string[]) =>
    request<Drawing>(`/api/drawings/${id}/fix`, json({ issue_ids: issueIds })),
  ignore: (id: string, issueIds: string[], ignored: boolean) =>
    request<Drawing>(`/api/drawings/${id}/ignore`, json({ issue_ids: issueIds, ignored })),
  dxfUrl: (id: string) => `/api/drawings/${id}/dxf`,

  quote: (items: CartItem[], preorder: boolean) =>
    request<Quote>("/api/quote", json({ items, preorder })),
  createOrder: (
    items: CartItem[],
    preorder: boolean,
    customer: { name: string; contact: string; comment: string },
  ) => request<Order>("/api/orders", json({ items, preorder, customer })),
  orderByToken: (token: string) => request<Order>(`/api/orders/${token}`),

  operator: {
    orders: () => request<Order[]>("/api/operator/orders", {}, true),
    order: (id: number) => request<Order>(`/api/operator/orders/${id}`, {}, true),
    feedback: (id: number, text: string, status: string | null) =>
      request<Order>(`/api/operator/orders/${id}/feedback`, json({ text, status }), true),
    status: (id: number, status: string) =>
      request<Order>(`/api/operator/orders/${id}/status`, json({ status }), true),
    plan: (id: number) => request<Order>(`/api/operator/orders/${id}/plan`, { method: "POST" }, true),
    start: (id: number) =>
      request<Order>(`/api/operator/orders/${id}/start`, { method: "POST" }, true),
    sheets: (includeInactive = false) =>
      request<StockSheet[]>(`/api/operator/sheets?include_inactive=${includeInactive}`, {}, true),
    addSheets: (body: {
      material_id: string;
      thickness: number;
      width: number;
      height: number;
      count: number;
      note: string;
    }) => request<StockSheet[]>("/api/operator/sheets", json(body), true),
    removeSheet: (id: number) =>
      request<{ ok: boolean }>(`/api/operator/sheets/${id}`, { method: "DELETE" }, true),
  },
};

export function money(v: number, currency = "грн") {
  return `${v.toLocaleString("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

export function pct(v: number) {
  return `${Math.round(v * 100)}%`;
}
