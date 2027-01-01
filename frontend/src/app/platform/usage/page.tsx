"use client";

import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Meter } from "@/components/Meter";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { platform } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useAction } from "@/lib/useAction";
import { useLoad } from "@/lib/useLoad";

export default function PlatformUsagePage() {
  const { t } = useI18n();
  const { data, error, reload } = useLoad(() => platform.usage(), []);
  const { busy, error: saveError, run } = useAction();
  const [cap, setCap] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setSaved(false);
    if (await run(async () => { await platform.setCap(Number(cap)); await reload(); })) { setCap(null); setSaved(true); }
  };
  return (
    <>
      <h1>{t("menu.usage")}</h1>
      {data && (
        <section className="card max-w-md space-y-4">
          <h2>{t("platform.usedCap")}</h2>
          <Meter label={t("platform.usedCap")} used={data.used_usd} limit={data.cap_usd} />
          <form onSubmit={save} className="space-y-3">
            <TextField label={t("platform.cap")} help={t("platform.capHelp")} type="number" min={0} step={0.01} required value={cap ?? data.cap_usd} onChange={(e) => setCap(e.target.value)} />
            <Notice kind="error">{saveError}</Notice>
            {saved && <Notice kind="success">{t("common.saved")}</Notice>}
            <button className="btn btn-primary" disabled={busy || cap === null}>{t("common.save")}</button>
          </form>
        </section>
      )}
      <PagedTable list={{ items: data?.organisations ?? null, error, page: 0, hasNext: false, setPage: () => {} }} headers={[t("common.name"), t("platform.orgCap")]} row={(o) => (
        <tr key={o.id}><td>{o.name}</td><td><Meter label={o.name} used={o.used_usd} limit={o.limit_usd} /></td></tr>
      )} />
    </>
  );
}
