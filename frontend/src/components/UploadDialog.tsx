"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/Dialog";
import { SelectField, TextField } from "@/components/Field";
import { FileField, fileProblem } from "@/components/FileField";
import { Icon } from "@/components/Icon";
import { Problem } from "@/components/Problem";
import { documents } from "@/lib/api";
import { Told } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { isWideAdmin, useSession } from "@/lib/session";
import { useAction } from "@/lib/useAction";
import type { Category } from "@/types/api";

export function UploadDialog({ categories, onClose, onDone }: { categories: Category[]; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const { me } = useSession();
  const { busy, error, setError, run } = useAction();
  const [file, setFile] = useState<File | null>(null);
  const [values, setValues] = useState({ title: "", category_id: "", access_level: "1", department_id: "" });
  const set = (name: keyof typeof values) => (e: { target: { value: string } }) => setValues({ ...values, [name]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    const problem = fileProblem(file);
    if (problem) { setError(new Told("file", t(problem))); return; }
    const department_id = values.department_id === "wide" ? null : values.department_id;
    if (await run(() => documents.upload({ ...values, department_id, file }))) onDone();
  };
  return (
    <Dialog title={t("documents.upload")} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <TextField label={t("documents.uploadTitle")} minLength={2} maxLength={255} required value={values.title} onChange={set("title")} />
        <SelectField label={t("documents.category")} required value={values.category_id} onChange={set("category_id")}>
          <option value="" />
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </SelectField>
        <SelectField label={t("documents.department")} required value={values.department_id} onChange={set("department_id")}>
          <option value="" />
          {isWideAdmin(me) && <option value="wide">{t("documents.wide")}</option>}
          {me.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </SelectField>
        <SelectField label={t("documents.level")} help={t("documents.levelHelp")} value={values.access_level} onChange={set("access_level")}>
          {[1, 2, 3].map((n) => <option key={n}>{n}</option>)}
        </SelectField>
        <FileField onPick={setFile} />
        <Problem error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name="upload" />}{t("documents.upload")}</button>
        </div>
      </form>
    </Dialog>
  );
}
