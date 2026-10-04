import type { OrderStatus } from "@/lib/types";
import { Badge } from "./ui";

const COLORS: Record<OrderStatus, "green" | "red" | "amber" | "blue" | "slate"> = {
  new: "blue",
  needs_changes: "amber",
  awaiting_material: "amber",
  in_progress: "blue",
  done: "green",
  cancelled: "slate",
};

export function OrderStatusBadge({ status, label }: { status: OrderStatus; label: string }) {
  return <Badge color={COLORS[status]}>{label}</Badge>;
}
