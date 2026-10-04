// Типи відповідей API (див. src/laser_mvp/web/services.py)

export type Pt = [number, number];

export type Fix =
  | { action: "join"; a: Pt; b: Pt }
  | { action: "delete"; handle: string };

export type Issue = {
  id: string;
  level: "error" | "warning";
  code: string;
  message: string;
  at: Pt | null;
  fix: Fix | null;
  ignored: boolean;
};

export type Stroke = {
  points: Pt[];
  closed: boolean;
  status: "ok" | "open" | "duplicate";
  entity: string;
};

export type Analysis = {
  ok: boolean;
  bbox: [number, number, number, number];
  size_mm: Pt;
  cut_length_mm: number;
  pierces: number;
  net_area_mm2: number;
  outline_exact: boolean;
  hole_sizes_mm: number[];
  unit_scale: number;
  strokes: Stroke[];
  issues: Issue[];
};

export type Drawing = {
  id: string;
  filename: string;
  analysis: Analysis;
  outline: string;
  open_errors: number;
  fixes_applied: number;
};

export type CatalogThickness = { thickness: number; sheets: number; stock_m2: number };
export type CatalogMaterial = {
  id: string;
  grade: string;
  name: string;
  price_per_kg: number;
  sheet_sizes: Pt[];
  thicknesses: CatalogThickness[];
};
export type Catalog = {
  categories: { name: string; materials: CatalogMaterial[] }[];
  pricing: { currency: string; setup_fee: number; min_order: number };
};

export type CartItem = {
  id: string;
  drawing_id: string;
  filename: string;
  material_id: string;
  thickness: number;
  quantity: number;
};

export type ItemPrice = {
  metal: number;
  cutting: number;
  piercing: number;
  total: number;
  unit: number;
  metal_kg: number;
  cut_length_m: number;
  pierces: number;
  time_min: number;
};

export type QuoteItem = {
  id: string;
  drawing_id: string | null;
  filename: string | null;
  material_id: string | null;
  material_label: string | null;
  thickness: number;
  quantity: number;
  outline: string;
  errors: string[];
  warnings: string[];
  price: ItemPrice | null;
};

export type Placement = { key: string; rotation: number; dx: number; dy: number };

export type SheetUsage = {
  sheet_id: number | string;
  is_new: boolean;
  label: string;
  bbox: [number, number, number, number];
  outline: string;
  remnant: string;
  placements: Placement[];
  consumed_m2: number;
  utilization: number;
};

export type Suggestion = {
  material_id: string;
  thickness: number;
  label: string;
  reason: string;
  stock_m2: number;
};

export type BatchStatus = "ok" | "insufficient" | "preorder" | "too_large";

export type Batch = {
  material_id: string;
  thickness: number;
  label: string;
  status: BatchStatus;
  message: string;
  items: string[];
  missing: Record<string, number>;
  suggestions: Suggestion[];
  sheets: SheetUsage[];
  utilization: number;
  consumed_m2: number;
  price: number;
  search: { evaluations: number; generations: number; elapsed_s: number };
};

export type Quote = {
  currency: string;
  items: QuoteItem[];
  batches: Batch[];
  subtotal: number;
  setup_fee: number;
  min_order: number;
  min_order_applied: boolean;
  total: number;
  preorder: boolean;
  can_order: boolean;
  blocking: string[];
};

export type OrderItem = Omit<QuoteItem, "outline">;

export type Feedback = { at: string; text: string; status: string | null };

export type PlanBatch = {
  label: string;
  items: string[];
  outlines: Record<string, string>;
  sheets: SheetUsage[];
  missing: Record<string, number>;
  utilization: number;
};
export type Plan = { created_at: string; complete: boolean; batches: PlanBatch[] };

export type OrderStatus =
  | "new"
  | "needs_changes"
  | "awaiting_material"
  | "in_progress"
  | "done"
  | "cancelled";

export type Order = {
  id: number;
  token: string;
  status: OrderStatus;
  status_label: string;
  customer_name: string;
  contact: string | null;
  comment: string;
  preorder: boolean;
  items: OrderItem[];
  quote: {
    currency: string;
    subtotal: number;
    setup_fee: number;
    min_order: number;
    min_order_applied: boolean;
    total: number;
    batches: { label: string; status: BatchStatus; price: number; utilization: number }[];
  };
  feedback: Feedback[];
  created_at: string;
  drawings?: Record<string, Drawing>;
  plan_preview?: Plan | null;
  plan?: Plan | null;
};

export type StockSheet = {
  id: number;
  material_id: string;
  material: string;
  thickness: number;
  width: number;
  height: number;
  status: "available" | "used" | "removed";
  note: string;
  version: number;
  area_m2: number;
  used_pct: number;
  outline: string;
  updated_at: string;
};
