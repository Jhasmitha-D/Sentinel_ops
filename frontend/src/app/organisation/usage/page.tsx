"use client";

import { Meter } from "@/components/Meter";
import { Notice } from "@/components/Notice";
import { organisation } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useLoad } from "@/lib/useLoad";

export default function OrganisationUsagePage() {
  const { t } = useI18n();
  const { data, error } = useLoad(() => organisation.spend(), []);
  if (error) return <Notice kind="error">{errorText(error, t)}</Notice>;
  if (!data) return <p className="text-sm">{t("common.loading")}</p>;
  return (
    <>
      <h1>{t("org.usage")}</h1>
      {data.platform_cap_reached && <Notice kind="error">{t("usage.platformCap")}</Notice>}
      {data.state !== "ok" && <Notice kind={data.state === "blocked" ? "error" : "warning"}><strong>{t(`spendState.${data.state}`)}.</strong> {data.reason}</Notice>}
      {data.reindex && <Notice kind={data.reindex.status === "paused" ? "warning" : "info"}>{t(data.reindex.status === "paused" ? "usage.reindexPaused" : "usage.reindexRunning")} {data.reindex.reason}</Notice>}
      <section className="card max-w-md space-y-3">
        <h2>{t("usage.month")}</h2>
        <Meter label={t("settings.monthly")} used={data.month_used_usd} limit={data.month_limit_usd} />
      </section>
      <section className="space-y-3">
        <h2>{t("usage.daily")}</h2>
        <p className="text-sm text-slate-600">{t("settings.spendHelp")} {t("usage.note")}</p>
        {data.daily.length === 0 ? <p className="text-sm">{t("common.empty")}</p> : (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="table">
              <thead><tr><th>{t("documents.department")}</th><th>{t("usage.user")}</th><th>{t("usage.daily")}</th><th>{t("common.status")}</th></tr></thead>
              <tbody>
                {data.daily.map((d) => (
                  <tr key={`${d.department_id}-${d.user_email}`}>
                    <td>{d.department_name ?? t("usage.noDepartment")}</td><td>{d.user_email ?? t("common.all")}</td>
                    <td><Meter label={d.department_name ?? t("usage.noDepartment")} used={d.used_usd} limit={d.limit_usd} /></td><td>{t(`spendState.${d.state}`)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
