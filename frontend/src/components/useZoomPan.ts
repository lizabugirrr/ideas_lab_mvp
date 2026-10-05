"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type Box = { x: number; y: number; w: number; h: number };

/** Масштабування колесом / двома пальцями і перетягування для SVG з viewBox. */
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

  // Активні дотики: один палець — перетягування, два — щипковий зум
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ dist: number; cx: number; cy: number; view: Box } | null>(null);

  const startGesture = useCallback((v: Box) => {
    const pts = [...pointers.current.values()];
    drag.current = null;
    pinch.current = null;
    if (pts.length === 1) drag.current = { x: pts[0].x, y: pts[0].y, view: v };
    else if (pts.length >= 2) {
      const [a, b] = pts;
      pinch.current = {
        dist: Math.hypot(a.x - b.x, a.y - b.y) || 1,
        cx: (a.x + b.x) / 2,
        cy: (a.y + b.y) / 2,
        view: v,
      };
    }
  }, []);

  const onPointerDown = useCallback(
    (e: React.PointerEvent) => {
      pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
      (e.target as Element).setPointerCapture?.(e.pointerId);
      startGesture(view);
    },
    [view, startGesture],
  );
  const onPointerMove = useCallback((e: React.PointerEvent) => {
    const svg = ref.current;
    if (!svg || !pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const rect = svg.getBoundingClientRect();
    const p = pinch.current;
    if (p) {
      const [a, b] = [...pointers.current.values()];
      const k = p.dist / (Math.hypot(a.x - b.x, a.y - b.y) || 1);
      const v = p.view;
      const s = Math.max(v.w / rect.width, v.h / rect.height);
      // точка між пальцями на початку жесту йде за пальцями
      const ox = v.x + (v.w - rect.width * s) / 2 + (p.cx - rect.left) * s;
      const oy = v.y + (v.h - rect.height * s) / 2 + (p.cy - rect.top) * s;
      const cx = (a.x + b.x) / 2;
      const cy = (a.y + b.y) / 2;
      setView({
        x: ox - (ox - v.x) * k - (cx - p.cx) * s * k,
        y: oy - (oy - v.y) * k - (cy - p.cy) * s * k,
        w: v.w * k,
        h: v.h * k,
      });
      return;
    }
    const d = drag.current;
    if (!d) return;
    const s = Math.max(d.view.w / rect.width, d.view.h / rect.height);
    setView({ ...d.view, x: d.view.x - (e.clientX - d.x) * s, y: d.view.y - (e.clientY - d.y) * s });
  }, []);
  const onPointerUp = useCallback(
    (e: React.PointerEvent) => {
      pointers.current.delete(e.pointerId);
      startGesture(view); // палець, що лишився, продовжує перетягування
    },
    [view, startGesture],
  );

  return {
    ref,
    view,
    setView,
    reset: () => setView(initial),
    handlers: { onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp },
  };
}
