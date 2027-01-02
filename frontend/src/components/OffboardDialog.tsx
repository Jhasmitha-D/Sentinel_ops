"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/Dialog";
import { TextArea, TextField } from "@/components/Field";
import { Notice } from "@/components/Notice";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { OffboardChoice, OffboardRequest, Organisation } from "@/types/api";

const CHOICES: OffboardChoice[] = ["export_then_delete", "delete_now", "keep_until"];
const tomorrow = () => new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);

export function OffboardDialog({ org, onSave, onClose }: { org: Organisation; onSave: (body: OffboardRequest) => Promise<unknown>; onClose: () => void }) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [choice, setChoice] = useState<OffboardChoice | null>(null);
  const [values, setValues] = useState({ keep_until: "", reason: "", confirm_name: "" });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const { keep_until, ...rest } = values;
    if (await run(() => onSave({ choice: choice!, ...rest, ...(choice === "keep_until" && { keep_until }) }))) onClose();
  };
  return (
    <Dialog title={`${t("platform.offboard")}: ${org.name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm">{t("platform.offboardHelp")}</p>
        <blockquote className="border-l-4 border-line pl-3 text-sm whitespace-pre-wrap">{org.contract_terms || t("platform.noTerms")}</blockquote>
        <fieldset className="space-y-2 text-sm">
          <legend className="font-medium">{t("platform.choice")}</legend>
          {CHOICES.map((c) => (
            <label key={c} className="flex gap-2"><input type="radio" name="choice" required className="size-4 accent-main" checked={choice === c} onChange={() => setChoice(c)} />{t(`offboard.${c}`)}</label>
          ))}
        </fieldset>
        {choice === "keep_until" && <TextField label={t("platform.keepUntil")} type="date" min={tomorrow()} required value={values.keep_until} onChange={(e) => setValues({ ...values, keep_until: e.target.value })} />}
        <TextArea label={t("common.reason")} required value={values.reason} onChange={(e) => setValues({ ...values, reason: e.target.value })} />
        <Notice kind="warning">{t("platform.offboardWarning")}</Notice>
        <TextField label={t("platform.typeName", { name: org.name })} required autoComplete="off" value={values.confirm_name} onChange={(e) => setValues({ ...values, confirm_name: e.target.value })} />
        <Problem error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-danger" aria-busy={busy} disabled={busy || !choice || values.confirm_name !== org.name}>{t("platform.offboard")}</button>
        </div>
      </form>
    </Dialog>
  );
}
