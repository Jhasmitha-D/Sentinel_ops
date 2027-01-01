"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

/** A modal window. Mount it to open; Escape calls onClose. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog
      ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }}
      className="m-auto w-full max-w-lg rounded-lg border border-slate-300 bg-white p-6 backdrop:bg-slate-900/50"
    >
      <h2 id={id} className="mb-4 text-lg">{title}</h2>
      <div className="space-y-4">{children}</div>
    </dialog>
  );
}
