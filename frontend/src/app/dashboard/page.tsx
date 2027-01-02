"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Badge } from "@/components/Badge";
import { Empty } from "@/components/Empty";
import { Icon, type IconName } from "@/components/Icon";
import { Loading } from "@/components/Loading";
import { Meter } from "@/components/Meter";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { StatTile } from "@/components/StatTile";
import { documents, incidents, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAdmin, isAnalyst, isWideAdmin, useSession } from "@/lib/session";
import { passQuestion } from "@/lib/status";
import { useLoad } from "@/lib/useLoad";
import type { DocumentStatus, Me } from "@/types/api";

const MAX = 200; // The most one request returns.
const SHOWN = 5;
const count = (list: unknown[]) => list.length >= MAX ? `${MAX}+` : String(list.length);

/** Each part is loaded on its own, so one failure does not hide the others. Only what the role may see is requested. */
async function loadAll(me: Me) {
  const withStatus = (status: DocumentStatus) => documents.list({ status, limit: MAX });
  const [recent, failed, held, waiting, open, spend, requests] = await Promise.allSettled([
    documents.list({ limit: SHOWN }),
    withStatus("failed"),
    withStatus("held"),
    Promise.all([withStatus("queued"), withStatus("processing")]).then((lists) => lists.flat()),
    isAnalyst(me) ? incidents.list({ status: "open", limit: MAX }) : null,
    isWideAdmin(me) ? organisation.spend() : null,
    isWideAdmin(me) ? organisation.accessRequests({ limit: MAX }).then((all) => all.filter((r) => r.status === "pending")) : null,
  ]);
  return { recent, failed, held, waiting, open, spend, requests, at: new Date().toISOString() };
}
const valueOf = <T,>(result: PromiseSettledResult<T>) => result.status === "fulfilled" ? result.value : null;
const errorOf = (result: PromiseSettledResult<unknown>) => result.status === "rejected" ? result.reason as unknown : null;

export default function DashboardPage() {
  const { t, label, date } = useI18n();
  const { me } = useSession();
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const { data, reload } = useLoad(() => loadAll(me), [me.user_id, me.tenant_id]);
  useEffect(() => {
    const onFocus = () => void reload();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [reload]);
  const refresh = async () => { setRefreshing(true); await reload(); setRefreshing(false); };
  const ask = (e: FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    passQuestion(question.trim());
    router.push("/workspace");
  };

  const failed = data && valueOf(data.failed), held = data && valueOf(data.held), waiting = data && valueOf(data.waiting);
  const open = data && valueOf(data.open), spend = data && valueOf(data.spend), requests = data && valueOf(data.requests);
  const recent = data && valueOf(data.recent);
  const failure = data && [data.recent, data.failed, data.held, data.waiting, data.open, data.spend, data.requests].map(errorOf).find(Boolean);
  // What the tiles below do not already count.
  const todo: { icon: IconName; text: string; href: string }[] = [];
  if (!me.ai_ready) todo.push({ icon: "spark", text: t("dashboard.aiOff"), href: isWideAdmin(me) ? "/organisation/settings" : "/workspace" });
  if (isAdmin(me) && held?.length) todo.push({ icon: "lock", text: t("dashboard.todoHeld", { count: count(held) }), href: "/documents" });
  if (spend && (spend.state !== "ok" || spend.platform_cap_reached)) todo.push({ icon: "money", text: t("dashboard.todoSpend"), href: "/organisation/usage" });

  const calm = !todo.length && !open?.length && !failed?.length && !requests?.length && !failure;

  return (
    <>
      <PageHeader icon="dashboard" title={t("menu.dashboard")}>
        <div className="flex items-center gap-2 text-xs text-muted">
          {data && <span>{t("dashboard.updated", { time: date(data.at) })}</span>}
          <button type="button" className="btn px-2" aria-label={t("dashboard.refresh")} title={t("dashboard.refresh")} aria-busy={refreshing} disabled={refreshing} onClick={refresh}>{!refreshing && <Icon name="refresh" />}</button>
        </div>
      </PageHeader>

      <form onSubmit={ask} className="flex gap-2 rounded-lg bg-main p-3">
        <input aria-label={t("workspace.question")} className="input min-h-11 border-surface text-dark" maxLength={4000} disabled={!me.ai_ready} placeholder={t(isAnalyst(me) ? "workspace.placeholderAnalyst" : "workspace.placeholder")} value={question} onChange={(e) => setQuestion(e.target.value)} />
        <button className="btn btn-primary min-h-11 px-4" disabled={!me.ai_ready || !question.trim()}><Icon name="send" />{t("workspace.send")}</button>
      </form>

      {!data ? <Loading rows={6} /> : (
        <>
          <Problem error={failure} onRetry={refresh} />
          <section aria-label={t("dashboard.todo")}>
            {todo.length > 0 ? (
              <div className="rounded-lg border border-accent bg-warn-soft p-3">
                <h2 className="mb-1 flex items-center gap-2"><Icon name="alert" className="size-5 text-warn" />{t("dashboard.todo")}</h2>
                <ul className="grid gap-x-4 sm:grid-cols-2 xl:grid-cols-3">
                  {todo.map((item) => <li key={item.text}><Link href={item.href} className="flex items-center gap-2 py-1 text-dark"><Icon name={item.icon} className="size-4 text-warn" />{item.text}</Link></li>)}
                </ul>
              </div>
            ) : calm && <p className="flex items-center gap-2 rounded-lg border border-ok-line bg-ok-soft p-3 font-medium text-ok"><Icon name="check" className="size-5" />{t("dashboard.allGood")}</p>}
          </section>

          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
            {open && <StatTile icon="alert" label={t("dashboard.openIncidents")} value={count(open)} alert={open.length > 0} href="/incidents" />}
            {waiting && <StatTile icon="clock" label={t("dashboard.processing")} value={count(waiting)} href="/documents" />}
            {failed && <StatTile icon="document" label={t("dashboard.failed")} value={count(failed)} alert={failed.length > 0} href="/documents" />}
            {requests && <StatTile icon="key" label={t("dashboard.requests")} value={count(requests)} alert={requests.length > 0} href="/organisation/access-requests" />}
          </div>

          <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-2 xl:grid-cols-3">
            {open && (
              <section className="card space-y-2 p-3">
                <h2 className="flex items-center gap-2"><Icon name="alert" className="size-4 text-main" />{t("dashboard.openIncidents")}</h2>
                {open.length === 0 ? <Empty icon="check" /> : (
                  <ul className="divide-y divide-line">
                    {open.slice(0, SHOWN).map((i) => (
                      <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                        <span className="min-w-0"><span className="block truncate font-medium">{i.summary}</span><span className="text-xs text-muted">{date(i.confirmed_at ?? i.created_at)}</span></span>
                        <Badge code={i.severity}>{t(`severity.${i.severity}`)}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
            {recent && (
              <section className="card space-y-2 p-3">
                <h2 className="flex items-center gap-2"><Icon name="document" className="size-4 text-main" />{t("dashboard.recent")}</h2>
                {recent.length === 0 ? <Empty icon="document" /> : (
                  <ul className="divide-y divide-line">
                    {recent.map((d) => (
                      <li key={d.id} className="flex items-center justify-between gap-2 py-2">
                        <span className="min-w-0"><span className="block truncate font-medium">{d.title}</span><span className="text-xs text-muted">{date(d.created_at)}</span></span>
                        <Badge code={d.status}>{label("docStatus", d.status)}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
            {spend && (
              <section className="card space-y-2 p-3">
                <h2 className="flex items-center gap-2"><Icon name="money" className="size-4 text-main" />{t("settings.spend")}</h2>
                <Meter label={t("settings.monthly")} used={spend.month_used_usd} limit={spend.month_limit_usd} />
                <Badge code={spend.state}>{t(`spendState.${spend.state}`)}</Badge>
              </section>
            )}
          </div>
        </>
      )}
    </>
  );
}
