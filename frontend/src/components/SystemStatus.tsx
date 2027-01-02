"use client";

import { useEffect, useRef } from "react";
import { Icon } from "@/components/Icon";
import { API_URL } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { dismiss, notify, setReachable, useOnline, useStatus } from "@/lib/status";

const RETRY_MS = 5000;

/** Always on the page: a bar while requests run, a banner while the server is away, and short confirmations. */
export function SystemStatus() {
  const { t } = useI18n();
  const { pending, reachable, toasts } = useStatus();
  const online = useOnline();
  const lost = !online || !reachable;
  const wasLost = useRef(false);
  useEffect(() => {
    if (!lost) {
      if (wasLost.current) notify(t("status.back"));
      wasLost.current = false;
      return;
    }
    wasLost.current = true;
    const probe = () => { fetch(`${API_URL}/health`, { cache: "no-store" }).then((r) => r.text()).then(() => setReachable(true), () => {}); };
    probe(); // Also runs at once when the computer itself is online again.
    const timer = setInterval(probe, RETRY_MS);
    return () => clearInterval(timer);
  }, [lost, online, t]);
  return (
    <>
      {pending > 0 && <div data-testid="activity" aria-hidden="true" className="fixed inset-x-0 top-0 z-50 h-1 bg-accent motion-safe:animate-pulse" />}
      <div aria-live="assertive">
        {lost && (
          <div className="flex items-center justify-center gap-2 bg-dark px-3 py-2 text-surface">
            <Icon name="offline" className="size-4 text-accent" /><span>{t(online ? "status.unreachable" : "status.offline")}</span><i className="spinner" />
          </div>
        )}
      </div>
      <div aria-live="polite" className="fixed inset-x-3 bottom-3 z-50 flex flex-col items-end gap-2 empty:hidden">
        {toasts.map((toast) => (
          <div key={toast.id} className="flex max-w-sm items-center gap-2 rounded-lg bg-dark px-3 py-2 text-surface shadow-lg">
            <Icon name="check" className="size-4 text-accent" /><span className="wrap-anywhere">{toast.text}</span>
            <button type="button" aria-label={t("common.close")} className="cursor-pointer p-1" onClick={() => dismiss(toast.id)}><Icon name="close" /></button>
          </div>
        ))}
      </div>
    </>
  );
}
