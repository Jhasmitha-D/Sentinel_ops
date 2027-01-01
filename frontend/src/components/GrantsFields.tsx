"use client";

import { CheckField, SelectField } from "@/components/Field";
import { useI18n } from "@/lib/i18n";
import type { Grants, IdName } from "@/types/api";

export const NO_GRANTS: Grants = { all_departments: false, department_ids: [], primary_department_id: null };

export function GrantsFields({ departments, value, onChange }: { departments: IdName[]; value: Grants; onChange: (value: Grants) => void }) {
  const { t } = useI18n();
  const options = value.all_departments ? departments : departments.filter((d) => value.department_ids.includes(d.id));
  const toggle = (id: string, on: boolean) => {
    const department_ids = on ? [...value.department_ids, id] : value.department_ids.filter((x) => x !== id);
    const keepsPrimary = department_ids.includes(value.primary_department_id ?? "");
    onChange({ ...value, department_ids, primary_department_id: keepsPrimary ? value.primary_department_id : department_ids[0] ?? null });
  };
  return (
    <>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{t("grants.departments")}</legend>
        <CheckField label={t("grants.all")} help={t("grants.adminWide")} checked={value.all_departments} onChange={(e) => onChange({ ...value, all_departments: e.target.checked })} />
        {!value.all_departments && departments.map((d) => (
          <CheckField key={d.id} label={d.name} checked={value.department_ids.includes(d.id)} onChange={(e) => toggle(d.id, e.target.checked)} />
        ))}
      </fieldset>
      <SelectField label={t("grants.primary")} help={t("grants.primaryHelp")} required value={options.some((d) => d.id === value.primary_department_id) ? value.primary_department_id! : ""} onChange={(e) => onChange({ ...value, primary_department_id: e.target.value || null })}>
        <option value="">{t("grants.choose")}</option>
        {options.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
      </SelectField>
    </>
  );
}
