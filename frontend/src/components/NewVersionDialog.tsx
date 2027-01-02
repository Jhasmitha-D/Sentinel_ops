"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/Dialog";
import { FileField, fileProblem } from "@/components/FileField";
import { Icon } from "@/components/Icon";
import { Problem } from "@/components/Problem";
import { documents } from "@/lib/api";
import { Told } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { DocumentItem } from "@/types/api";

export function NewVersionDialog({ document, onClose, onDone }: { document: DocumentItem; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const { busy, error, setError, run } = useAction();
  const [file, setFile] = useState<File | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    const problem = fileProblem(file);
    if (problem) { setError(new Told("file", t(problem))); return; }
    if (await run(() => documents.addVersion(document.id, file))) onDone();
  };
  return (
    <Dialog title={t("documents.newVersionTitle", { title: document.title })} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm">{t("documents.newVersionHelp")}</p>
        <FileField onPick={setFile} />
        <Problem error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name="upload" />}{t("documents.newVersion")}</button>
        </div>
      </form>
    </Dialog>
  );
}
