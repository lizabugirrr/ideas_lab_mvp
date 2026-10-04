"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type Box = { x: number; y: number; w: number; h: number };

/** Масштабування колесом і перетягування для SVG з viewBox. */
export function useZoomPan(initial: Box) {
  const [view, setView] = useState<Box>(initial);
  const ref = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; y: number; view: Box } | null>(null);

  // Нове креслення — новий початковий вигляд
  const key = `${initial.x},${initial.y},${initial.w},${initial.h}`;
  const [prevKey, setPrevKey] = useState(key);
  if (key !== prevKey) {
    setPrevKey(key);
    setView(initial);
  }

  useEffect(() => {
    const svg = ref.current;
    if (!svg) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = svg.getBoundingClientRect();
      setView((v) => {
        const k = e.deltaY > 0 ? 1.2 : 1 / 1.2;
        const s = Math.max(v.w / rect.width, v.h / rect.height);
        // точка під курсором лишається на місці (з урахуванням preserveAspectRatio)
        const ox = v.x + (v.w - rect.width * s) / 2 + (e.clientX - rect.left) * s;
        const oy = v.y + (v.h - rect.height * s) / 2 + (e.clientY - rect.top) * s;
        return { x: ox - (ox - v.x) * k, y: oy - (oy - v.y) * k, w: v.w * k, h: v.h * k };
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  const onPointerDown = useCallback(
    (e: React.PointerEvent) => {
      drag.current = { x: e.clientX, y: e.clientY, view };
      (e.target as Element).setPointerCapture?.(e.pointerId);
    },
    [view],
  );
  const onPointerMove = useCallback((e: React.PointerEvent) => {
    const d = drag.current;
    const svg = ref.current;
    if (!d || !svg) return;
    const rect = svg.getBoundingClientRect();
    const s = Math.max(d.view.w / rect.width, d.view.h / rect.height);
    setView({ ...d.view, x: d.view.x - (e.clientX - d.x) * s, y: d.view.y - (e.clientY - d.y) * s });
  }, []);
  const onPointerUp = useCallback(() => {
    drag.current = null;
  }, []);

  return {
    ref,
    view,
    setView,
    reset: () => setView(initial),
    handlers: { onPointerDown, onPointerMove, onPointerUp, onPointerLeave: onPointerUp },
  };
}
