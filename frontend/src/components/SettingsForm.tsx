"use client";

import { Icon } from "@/components/Icon";
import { useState, type FormEvent, type ReactNode } from "react";
import { Dialog } from "@/components/Dialog";
import { CheckField, SelectField, TextArea, TextField } from "@/components/Field";
import { Problem } from "@/components/Problem";
import { LANGUAGES, useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import type { EditableSettings, OrgSettings, RedactionType, Role, SettingsPatch } from "@/types/api";

export const SECTIONS = ["ai", "general", "signIn", "privacy", "documents", "chat", "spend"] as const;
export type SectionId = typeof SECTIONS[number];

const ROLES: Role[] = ["viewer", "analyst", "admin"];
const REDACTION: RedactionType[] = ["email", "national_id", "phone", "bank"];
const OCR = ["tesseract", "azure", "openai"] as const;

type Values = Omit<EditableSettings, "ai_mode" | "free_provider">;
type NumberKey = { [K in keyof Values]: Values[K] extends number ? K : never }[keyof Values];
type FlagKey = { [K in keyof Values]: Values[K] extends boolean ? K : never }[keyof Values];

function Section({ id, shown, title, children }: { id: SectionId; shown: SectionId; title: string; children: ReactNode }) {
  return <section data-section={id} hidden={id !== shown} className="card space-y-3"><h2>{title}</h2><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{children}</div></section>;
}

interface Props { settings: OrgSettings; shown: SectionId; onShow: (section: SectionId) => void; onSave: (patch: SettingsPatch) => Promise<unknown> }

/** Shows one section at a time but saves them together. Sends only the values that changed, so two Admins do not undo each other's work. */
export function SettingsForm({ settings, shown, onShow, onSave }: Props) {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const [changes, setChanges] = useState<Partial<Values>>({});
  const [emails, setEmails] = useState(settings.security_emails.join("\n"));
  const [askScan, setAskScan] = useState(false);
  const [saved, setSaved] = useState(false);
  const v: Values = { ...settings, ...changes };
  const set = (patch: Partial<Values>) => { setSaved(false); setChanges({ ...changes, ...patch }); };
  const toggle = <X,>(list: X[], item: X, on: boolean) => on ? [...list, item] : list.filter((x) => x !== item);

  const number = (key: NumberKey, label: string, min: number, max: number, step = 1, help?: string) => (
    <TextField key={key} label={label} help={help} type="number" required min={min} max={max} step={step} value={Number.isNaN(v[key]) ? "" : v[key]} onChange={(e) => set({ [key]: e.target.valueAsNumber })} />
  );
  const flag = (key: FlagKey, label: string) => <CheckField key={key} label={label} checked={v[key]} onChange={(e) => set({ [key]: e.target.checked })} />;

  const save = async (scan_existing_files?: boolean) => {
    const patch: SettingsPatch = { ...changes };
    const list = emails.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
    if (list.join() !== settings.security_emails.join()) patch.security_emails = list;
    if (scan_existing_files !== undefined) patch.scan_existing_files = scan_existing_files;
    setAskScan(false);
    if (await run(() => onSave(patch))) { setChanges({}); setEmails(list.join("\n")); setSaved(true); }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (v.malware_scan && !settings.malware_scan) setAskScan(true);
    else void save();
  };
  const unsaved = Object.keys(changes).length > 0 || emails !== settings.security_emails.join("\n");
  const discard = () => { setChanges({}); setEmails(settings.security_emails.join("\n")); };
  // A browser cannot point at a wrong value in a hidden section, so that section is opened first.
  const onInvalid = (e: FormEvent<HTMLFormElement>) => {
    const field = e.target as HTMLInputElement;
    const section = field.closest<HTMLElement>("[data-section]")?.dataset.section as SectionId | undefined;
    if (!section || section === shown) return;
    e.preventDefault();
    onShow(section);
    setTimeout(() => field.reportValidity());
  };
  const free = settings.ai_mode === "free";

  return (
    <form onSubmit={submit} onInvalidCapture={onInvalid} className="space-y-3">
      <Section id="general" shown={shown} title={t("settings.general")}>
        <SelectField label={t("settings.timezone")} help={t("settings.timezoneHelp")} value={v.timezone ?? ""} onChange={(e) => set({ timezone: e.target.value })}>
          {!settings.timezone && <option value="" />}
          {[...new Set([...(v.timezone ? [v.timezone] : []), "Asia/Kolkata", ...Intl.supportedValuesOf("timeZone")])].map((z) => <option key={z}>{z}</option>)}
        </SelectField>
        <TextArea label={t("settings.securityEmails")} help={t("settings.securityEmailsHelp")} value={emails} onChange={(e) => { setSaved(false); setEmails(e.target.value); }} />
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t("settings.languages")}</legend>
          {LANGUAGES.map((code) => <CheckField key={code} label={t(`language.${code}`)} checked={v.languages.includes(code)} disabled={code === v.default_language} onChange={(e) => set({ languages: toggle(v.languages, code, e.target.checked) })} />)}
        </fieldset>
        <SelectField label={t("settings.defaultLanguage")} value={v.default_language} onChange={(e) => set({ default_language: e.target.value as Values["default_language"] })}>
          {v.languages.map((code) => <option key={code} value={code}>{t(`language.${code}`)}</option>)}
        </SelectField>
      </Section>
      <Section id="signIn" shown={shown} title={t("settings.signIn")}>
        <SelectField label={t("settings.mfaPolicy")} value={v.mfa_policy} onChange={(e) => set({ mfa_policy: e.target.value as Values["mfa_policy"] })}>
          {(["off", "admins", "everyone"] as const).map((p) => <option key={p} value={p}>{t(`mfaPolicy.${p}`)}</option>)}
        </SelectField>
        {flag("google_login", t("settings.googleLogin"))}
        {number("lockout_attempts", t("settings.lockoutAttempts"), 1, 20, 1, t("settings.lockoutHelp"))}
        {number("lockout_minutes", t("settings.lockoutMinutes"), 1, 1440)}
      </Section>
      <Section id="privacy" shown={shown} title={t("settings.privacy")}>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t("settings.redaction")}</legend>
          {REDACTION.map((kind) => <CheckField key={kind} label={t(`redaction.${kind}`)} checked={v.redaction.includes(kind)} onChange={(e) => set({ redaction: toggle(v.redaction, kind, e.target.checked) })} />)}
        </fieldset>
        <CheckField
          label={t("settings.redactBefore")} checked={v.redact_before_openai}
          onChange={(e) => set({ redact_before_openai: e.target.checked, ...(e.target.checked && v.ocr_provider === "openai" && { ocr_provider: "tesseract" }) })}
        />
      </Section>
      <Section id="documents" shown={shown} title={t("settings.documents")}>
        <SelectField label={t("settings.ocr")} help={free ? t("settings.ocrFree") : v.redact_before_openai ? t("settings.ocrBlocked") : undefined} value={v.ocr_provider} onChange={(e) => set({ ocr_provider: e.target.value as Values["ocr_provider"] })}>
          {OCR.map((o) => <option key={o} value={o} disabled={(free && o !== "tesseract") || (o === "openai" && v.redact_before_openai)}>{t(`ocr.${o}`)}</option>)}
        </SelectField>
        <div className="space-y-2">
          {flag("malware_scan", t("settings.malware"))}
          {flag("citations", t("settings.citations"))}
          {flag("safety_check", t("settings.safety"))}
        </div>
        <fieldset className="grid grid-cols-3 gap-3 sm:col-span-2">
          <legend className="mb-1 text-sm font-medium">{t("settings.levels")}</legend>
          {ROLES.map((r) => (
            <SelectField key={r} label={t(`role.${r}`)} value={v.role_access_levels[r]} onChange={(e) => set({ role_access_levels: { ...v.role_access_levels, [r]: Number(e.target.value) } })}>
              {[1, 2, 3].map((n) => <option key={n}>{n}</option>)}
            </SelectField>
          ))}
        </fieldset>
      </Section>
      <Section id="chat" shown={shown} title={t("settings.chat")}>
        {flag("chat_history", t("settings.history"))}
        {number("chat_rate_per_minute", t("settings.rate"), 1, 1000)}
        {number("chat_retention_days", t("settings.chatRetention"), 1, 3650)}
        {number("log_retention_days", t("settings.logRetention"), 1, 3650)}
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">{t("settings.incidentRoles")}</legend>
          {ROLES.map((r) => <CheckField key={r} label={t(`role.${r}`)} checked={v.incident_roles.includes(r)} onChange={(e) => set({ incident_roles: toggle(v.incident_roles, r, e.target.checked) })} />)}
        </fieldset>
      </Section>
      <Section id="spend" shown={shown} title={t("settings.spend")}>
        <SelectField label={t("settings.spendMode")} help={t("settings.spendHelp")} value={v.spend_mode} onChange={(e) => set({ spend_mode: e.target.value as Values["spend_mode"] })}>
          {(["department", "department_user"] as const).map((m) => <option key={m} value={m}>{t(`spendMode.${m}`)}</option>)}
        </SelectField>
        {number("daily_limit_usd", t("settings.daily"), 0, 100000, 0.01)}
        {number("monthly_cap_usd", t("settings.monthly"), 0, 100000, 0.01)}
      </Section>
      <Problem error={error} />
      {(shown !== "ai" || unsaved) && (
        <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-2.5">
          <p role="status" className={`flex items-center gap-2 font-medium ${unsaved ? "text-warn" : saved ? "text-ok" : "text-muted"}`}>
            <Icon name={unsaved ? "pencil" : "check"} /><span>{t(unsaved ? "settings.unsaved" : saved ? "common.saved" : "settings.noChanges")}</span>
          </p>
          <div className="flex gap-2">
            {unsaved && <button type="button" className="btn" disabled={busy} onClick={discard}><Icon name="close" />{t("settings.discard")}</button>}
            <button className="btn btn-primary" aria-busy={busy} disabled={busy || !unsaved}>{!busy && <Icon name="check" />}{t("common.save")}</button>
          </div>
        </div>
      )}
      {askScan && (
        <Dialog title={t("settings.scanTitle")} onClose={() => setAskScan(false)}>
          <p className="text-sm">{t("settings.scanHelp")}</p>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn" onClick={() => save(false)}>{t("settings.scanNo")}</button>
            <button type="button" className="btn btn-primary" onClick={() => save(true)}>{t("settings.scanYes")}</button>
          </div>
        </Dialog>
      )}
    </form>
  );
}
