"use client";

import type { Placement } from "@/lib/types";

export const PART_COLORS = [
  "#3b82f6", "#f97316", "#10b981", "#ef4444", "#8b5cf6", "#eab308", "#06b6d4", "#ec4899",
];

type Props = {
  /** Габарит листа [x0, y0, x1, y1] */
  bbox: [number, number, number, number];
  /** Що є від листа зараз (SVG path, y догори) */
  outline: string;
  /** Що лишиться після порізки */
  remnant?: string;
  placements?: Placement[];
  /** Контур кожної позиції за ключем, у власних координатах */
  outlines?: Record<string, string>;
  colors?: Record<string, string>;
  /** Початковий розмір листа — штрихова рамка, щоб було видно вже вирізане */
  frame?: [number, number];
  className?: string;
};

/** Лист металу з розкладкою деталей (або реальна форма залишку). */
export function SheetView({
  bbox,
  outline,
  remnant,
  placements = [],
  outlines = {},
  colors = {},
  frame,
  className,
}: Props) {
  const [x0, y0, x1, y1] = frame ? [0, 0, frame[0], frame[1]] : bbox;
  const w = x1 - x0;
  const h = y1 - y0;
  const pad = Math.max(w, h) * 0.015;
  return (
    <svg
      viewBox={`${x0 - pad} ${-(y1 + pad)} ${w + 2 * pad} ${h + 2 * pad}`}
      className={`w-full rounded-md bg-white ${className ?? ""}`}
      preserveAspectRatio="xMidYMid meet"
    >
      <g transform="scale(1,-1)">
        {frame && (
          <rect
            x={0}
            y={0}
            width={frame[0]}
            height={frame[1]}
            fill="#f8fafc"
            stroke="#cbd5e1"
            strokeDasharray="6 4"
            vectorEffect="non-scaling-stroke"
          />
        )}
        <path d={outline} fill="#e2e8f0" fillRule="evenodd" stroke="#64748b" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        {remnant && placements.length > 0 && (
          <path d={remnant} fill="#bbf7d0" fillOpacity={0.55} fillRule="evenodd" stroke="none" />
        )}
        {placements.map((p, i) => (
          <path
            key={i}
            d={outlines[p.key] ?? ""}
            transform={`translate(${p.dx} ${p.dy}) rotate(${p.rotation})`}
            fill={colors[p.key] ?? PART_COLORS[0]}
            fillOpacity={0.85}
            fillRule="evenodd"
            stroke="#1e293b"
            strokeWidth={0.6}
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </g>
    </svg>
  );
}

export function colorMap(keys: string[]): Record<string, string> {
  return Object.fromEntries(keys.map((k, i) => [k, PART_COLORS[i % PART_COLORS.length]]));
}
