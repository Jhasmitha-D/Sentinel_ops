"use client";

import { Dialog } from "@/components/Dialog";
import { Notice } from "@/components/Notice";
import { useAction } from "@/lib/useAction";
import { useI18n } from "@/lib/i18n";

interface Props { title: string; text: string; action: string; onConfirm: () => Promise<unknown>; onClose: () => void }

/** Asks before a change and closes itself when the change succeeds. */
export function ConfirmDialog({ title, text, action, onConfirm, onClose }: Props) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  return (
    <Dialog title={title} onClose={onClose}>
      <p className="text-sm">{text}</p>
      <Notice kind="error">{error}</Notice>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button type="button" className="btn btn-danger" disabled={busy} onClick={async () => { if (await run(onConfirm)) onClose(); }}>{action}</button>
      </div>
    </Dialog>
  );
}
