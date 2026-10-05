"use client";

import { useRef, useState } from "react";
import { Spinner } from "../ui";

export function Uploader({ onFiles, busy }: { onFiles: (files: File[]) => void; busy: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFiles(Array.from(e.dataTransfer.files));
      }}
      className={`flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors ${
        over ? "border-blue-400 bg-blue-50" : "border-slate-300 bg-slate-50"
      }`}
    >
      <button
        type="button"
        disabled={busy}
        onClick={() => input.current?.click()}
        className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-slate-700 disabled:bg-slate-400"
      >
        {busy ? <Spinner className="border-slate-500 border-t-white" /> : <span aria-hidden>⬆</span>}
        Завантажити креслення
      </button>
      <p className="text-xs text-slate-500 pointer-coarse:hidden">або перетягніть сюди файли .dxf</p>
      <p className="hidden text-xs text-slate-500 pointer-coarse:block">файли .dxf з телефона, пошти чи хмари</p>
      <input
        ref={input}
        type="file"
        accept=".dxf,.dwg,application/dxf,image/vnd.dxf,image/x-dxf,application/octet-stream"
        multiple
        hidden
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []));
          e.target.value = "";
        }}
      />
    </div>
  );
}
