"use client";

import { PagedTable } from "@/components/PagedTable";
import { Loading } from "@/components/Loading";
import { Badge } from "@/components/Badge";
import { Meter } from "@/components/Meter";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useLoad } from "@/lib/useLoad";

export default function OrganisationUsagePage() {
  const { t } = useI18n();
  const { data, error, reload } = useLoad(() => organisation.spend(), []);
  if (error) return <Problem error={error} onRetry={() => void reload()} />;
  if (!data) return <Loading />;
  return (
    <>
      <PageHeader icon="money" title={t("org.usage")} />
      <Problem error={data.platform_cap_reached && t("usage.platformCap")} kind="limit" />
      {data.state !== "ok" && <Problem error={data.reason || " "} kind={data.state === "blocked" ? "blocked" : "limit"} title={t(`spendState.${data.state}`)} />}
      {data.reindex && <Notice kind={data.reindex.status === "paused" ? "warning" : "info"}>{t(data.reindex.status === "paused" ? "usage.reindexPaused" : "usage.reindexRunning")} {data.reindex.reason}</Notice>}
      <section className="card space-y-3">
        <h2>{t("usage.month")}</h2>
        <Meter label={t("settings.monthly")} used={data.month_used_usd} limit={data.month_limit_usd} />
      </section>
      <section className="space-y-3">
        <h2>{t("usage.daily")}</h2>
        <p className="text-sm text-muted">{t("settings.spendHelp")} {t("usage.note")}</p>
        <PagedTable
          icon="money" list={{ items: data.daily, error: null, page: 0, hasNext: false, setPage: () => {} }}
          headers={[t("documents.department"), t("usage.user"), t("usage.daily"), t("common.status")]}
          row={(d) => (
            <tr key={`${d.department_id}-${d.user_email}`}>
              <td>{d.department_name ?? t("usage.noDepartment")}</td>
              <td>{d.user_email ?? t("common.all")}</td>
              <td><Meter label={d.department_name ?? t("usage.noDepartment")} used={d.used_usd} limit={d.limit_usd} /></td>
              <td><Badge code={d.state}>{t(`spendState.${d.state}`)}</Badge></td>
            </tr>
          )}
        />
      </section>
    </>
  );
}
