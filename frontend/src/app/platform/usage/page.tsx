"use client";

import { Loading } from "@/components/Loading";
import { useState, type FormEvent } from "react";
import { TextField } from "@/components/Field";
import { Meter } from "@/components/Meter";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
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
      <PageHeader icon="money" title={t("menu.usage")} />
      {!data && !error && <Loading />}
      {data && (
        <section className="card space-y-3">
          <h2>{t("platform.usedCap")}</h2>
          <Meter label={t("platform.usedCap")} used={data.used_usd} limit={data.cap_usd} />
          <form onSubmit={save} className="grid items-end gap-3 sm:grid-cols-[1fr_auto]">
            <TextField label={t("platform.cap")} help={t("platform.capHelp")} type="number" min={0} step={0.01} required value={cap ?? data.cap_usd} onChange={(e) => setCap(e.target.value)} />
            <Problem error={saveError} />
            {saved && <Notice kind="success">{t("common.saved")}</Notice>}
            <button className="btn btn-primary" aria-busy={busy} disabled={busy || cap === null}>{t("common.save")}</button>
          </form>
        </section>
      )}
      <PagedTable list={{ items: data?.organisations ?? null, error, page: 0, hasNext: false, setPage: () => {} }} headers={[t("common.name"), t("platform.orgCap")]} row={(o) => (
        <tr key={o.id}><td>{o.name}</td><td><Meter label={o.name} used={o.used_usd} limit={o.limit_usd} /></td></tr>
      )} />
    </>
  );
}
