"use client";

import { useMemo, useState } from "react";
import type { Analysis, Issue } from "@/lib/types";
import { useZoomPan } from "./useZoomPan";

const STROKE = { ok: "#2563eb", open: "#dc2626", duplicate: "#9333ea" } as const;

type Props = {
  analysis: Analysis;
  selected?: string | null;
  onSelect?: (issueId: string | null) => void;
  className?: string;
  interactive?: boolean;
  legend?: boolean;
};

/** Креслення з підсвіткою проблем. Y догори (як у CAD). */
export function DrawingView({
  analysis,
  selected,
  onSelect,
  className,
  interactive = true,
  legend = true,
}: Props) {
  const [x0, y0, x1, y1] = analysis.bbox;
  const w = Math.max(x1 - x0, 1);
  const h = Math.max(y1 - y0, 1);
  const pad = Math.max(w, h) * 0.06;
  const initial = useMemo(
    () => ({ x: x0 - pad, y: -(y1 + pad), w: w + 2 * pad, h: h + 2 * pad }),
    [x0, y1, w, h, pad],
  );
  const { ref, view, setView, reset, handlers } = useZoomPan(initial);
  const marker = Math.max(w, h) * 0.018;

  // Вибрали проблему (тут або у списку) — наближаємо до неї
  const [prevSelected, setPrevSelected] = useState(selected);
  if (selected !== prevSelected) {
    setPrevSelected(selected);
    const issue = analysis.issues.find((i) => i.id === selected);
    if (issue?.at) {
      const [ax, ay] = issue.at;
      let size = Math.max(w, h) * 0.18;
      const f = issue.fix;
      if (f?.action === "join") {
        const d = Math.hypot(f.a[0] - f.b[0], f.a[1] - f.b[1]);
        size = Math.min(size, Math.max(d * 10, 2)); // розрив 0.1 мм має бути видно
      }
      setView({ x: ax - size / 2, y: -ay - size / 2, w: size, h: size });
    } else {
      setView(initial);
    }
  }

  const zoomedMarker = Math.min(marker, view.w * 0.04);

  return (
    <div className={`relative ${className ?? ""}`}>
      <svg
        ref={ref}
        viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
        className={`h-full w-full touch-none select-none rounded-lg bg-white ${interactive ? "cursor-grab active:cursor-grabbing" : ""}`}
        {...(interactive ? handlers : {})}
      >
        <g transform="scale(1,-1)">
          {analysis.strokes.map((s, i) => {
            const pts = s.points.map((p) => p.join(",")).join(" ");
            const common = {
              stroke: STROKE[s.status],
              strokeWidth: s.status === "ok" ? 1.4 : 2.4,
              fill: "none",
              vectorEffect: "non-scaling-stroke" as const,
              strokeLinejoin: "round" as const,
              strokeLinecap: "round" as const,
            };
            return s.closed ? (
              <polygon key={i} points={pts} {...common}>
                <title>{s.entity}</title>
              </polygon>
            ) : (
              <polyline key={i} points={pts} {...common}>
                <title>{s.entity}</title>
              </polyline>
            );
          })}
          {analysis.issues.map((issue) => (
            <IssueMarker
              key={issue.id}
              issue={issue}
              r={zoomedMarker}
              active={issue.id === selected}
              onClick={onSelect ? () => onSelect(issue.id === selected ? null : issue.id) : undefined}
            />
          ))}
        </g>
      </svg>
      {interactive && (
        <div className="absolute right-2 top-2 flex gap-1">
          <button
            type="button"
            onClick={() => {
              onSelect?.(null);
              reset();
            }}
            className="rounded-md border border-slate-200 bg-white/90 px-2 py-1 text-xs text-slate-600 shadow-sm hover:bg-slate-50 pointer-coarse:px-3 pointer-coarse:py-2"
          >
            Весь кресленик
          </button>
        </div>
      )}
      {legend && (
        <div className="pointer-events-none absolute bottom-2 left-2 right-2 flex flex-wrap gap-x-3 gap-y-0.5 rounded-md bg-white/90 px-2 py-1 text-[10px] sm:right-auto sm:text-[11px] text-slate-600">
          <Legend color={STROKE.ok} label="контур" />
          <Legend color={STROKE.open} label="розімкнений" />
          <Legend color={STROKE.duplicate} label="подвійна лінія" />
          <Legend color="#f59e0b" label="пропоноване з'єднання" dashed />
        </div>
      )}
    </div>
  );
}

function IssueMarker({
  issue,
  r,
  active,
  onClick,
}: {
  issue: Issue;
  r: number;
  active: boolean;
  onClick?: () => void;
}) {
  if (!issue.at) return null;
  const color = issue.ignored ? "#94a3b8" : issue.level === "error" ? "#dc2626" : "#f59e0b";
  const f = issue.fix;
  return (
    <g onClick={onClick} className={onClick ? "cursor-pointer" : undefined}>
      {f?.action === "join" && (
        <line
          x1={f.a[0]}
          y1={f.a[1]}
          x2={f.b[0]}
          y2={f.b[1]}
          stroke="#f59e0b"
          strokeWidth={2}
          strokeDasharray="4 3"
          vectorEffect="non-scaling-stroke"
        />
      )}
      <circle
        cx={issue.at[0]}
        cy={issue.at[1]}
        r={r * (active ? 1.4 : 1)}
        fill={color}
        fillOpacity={active ? 0.25 : 0.12}
        stroke={color}
        strokeWidth={active ? 2.5 : 1.5}
        vectorEffect="non-scaling-stroke"
      >
        <title>{issue.message}</title>
      </circle>
    </g>
  );
}

function Legend({ color, label, dashed }: { color: string; label: string; dashed?: boolean }) {
  return (
    <span className="flex items-center gap-1">
      <svg width="16" height="6">
        <line
          x1="0"
          y1="3"
          x2="16"
          y2="3"
          stroke={color}
          strokeWidth="2.5"
          strokeDasharray={dashed ? "4 3" : undefined}
        />
      </svg>
      {label}
    </span>
  );
}
