"use client";

import { useEffect, useState } from "react";
import { Badge } from "@/components/Badge";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { Icon } from "@/components/Icon";
import { NewVersionDialog } from "@/components/NewVersionDialog";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { PagedTable } from "@/components/PagedTable";
import { RowMenu } from "@/components/RowMenu";
import { UploadDialog } from "@/components/UploadDialog";
import { VersionsDialog } from "@/components/VersionsDialog";
import { documents, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAdmin, isWideAdmin, mayManageDocument, useSession } from "@/lib/session";
import { notify } from "@/lib/status";
import { useLoad, usePagedList } from "@/lib/useLoad";
import type { DocumentItem, DocumentStatus, ScanStatus } from "@/types/api";

const STATUSES: DocumentStatus[] = ["queued", "held", "processing", "ready", "failed", "archived"];
const SCAN_LOOK: Partial<Record<ScanStatus, string>> = { clean: "text-ok", infected: "text-danger", failed: "text-danger", pending: "text-warn" };
const REFRESH_MS = 5000;
type Open = { kind: "upload" } | { kind: "version" | "history" | "archive" | "remove"; item: DocumentItem };

export default function DocumentsPage() {
  const { t, label, date } = useI18n();
  const { me } = useSession();
  const [filters, setFilters] = useState({ q: "", category_id: "", department_id: "", status: "" });
  const [open, setOpen] = useState<Open | null>(null);
  const [uploaded, setUploaded] = useState(false);
  const { data: categories } = useLoad(() => organisation.categories(), []);
  const list = usePagedList((page) => documents.list({ ...filters, ...page }), [filters]);
  const { reload } = list;
  const working = list.items?.some((d) => d.status === "queued" || d.status === "processing");
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void reload(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [working, reload]);

  const set = (name: keyof typeof filters) => (e: { target: { value: string } }) => setFilters({ ...filters, [name]: e.target.value });
  const close = () => setOpen(null);
  const done = () => { setUploaded(true); close(); void reload(); };
  const wide = isWideAdmin(me);
  return (
    <>
      <PageHeader icon="document" title={t("documents.title")} help={t("documents.levelHelp")}>
        {isAdmin(me) && <button type="button" className="btn btn-primary" onClick={() => setOpen({ kind: "upload" })}><Icon name="upload" />{t("documents.upload")}</button>}
      </PageHeader>
      {uploaded && <Notice kind="success">{t("documents.uploaded")}</Notice>}
      {working && <Notice><span className="flex items-center gap-2"><i className="spinner" />{t("documents.working")}</span></Notice>}
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
        <TextField label={t("documents.search")} type="search" value={filters.q} onChange={set("q")} />
        <SelectField label={t("documents.category")} value={filters.category_id} onChange={set("category_id")}>
          <option value="">{t("common.all")}</option>
          {categories?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </SelectField>
        <SelectField label={t("documents.department")} value={filters.department_id} onChange={set("department_id")}>
          <option value="">{t("common.all")}</option>
          {me.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </SelectField>
        <SelectField label={t("common.status")} value={filters.status} onChange={set("status")}>
          <option value="">{t("common.all")}</option>
          {STATUSES.map((s) => <option key={s} value={s}>{t(`docStatus.${s}`)}</option>)}
        </SelectField>
      </div>
      <PagedTable
        list={list}
        icon="document"
        headers={[t("documents.uploadTitle"), t("documents.department"), t("documents.level"), t("documents.version"), t("common.status"), t("common.created"), ...(isAdmin(me) ? [t("common.actions")] : [])]}
        row={(d) => (
          <tr key={d.id}>
            <td><div className="font-semibold">{d.title}</div><div className="text-xs font-normal text-muted">{d.category_name}</div></td>
            <td>{d.department_name ?? t("documents.wide")}</td>
            <td><span className="inline-flex items-center gap-1"><Icon name="lock" className="size-3.5 text-muted" />{d.access_level}</span></td>
            <td>{d.version}</td>
            <td>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge code={d.status}>{label("docStatus", d.status)}</Badge>
                <span title={`${t("documents.scan")}: ${label("scan", d.scan_status)}`} className={SCAN_LOOK[d.scan_status] ?? "text-edge"}><Icon name="shield" /><span className="sr-only">{label("scan", d.scan_status)}</span></span>
                {d.error && <div className="w-full text-xs text-danger">{d.error}</div>}
              </div>
            </td>
            <td className="whitespace-nowrap">{date(d.created_at)}</td>
            {isAdmin(me) && (
              <td>
                {(wide || (mayManageDocument(me, d.department_id) && d.status !== "archived")) && (
                  <RowMenu name={d.title}>
                    {mayManageDocument(me, d.department_id) && d.status !== "archived" && (
                      <>
                        <button type="button" className="menu-item" onClick={() => setOpen({ kind: "version", item: d })}><Icon name="upload" />{t("documents.newVersion")}</button>
                        <button type="button" className="menu-item" onClick={() => setOpen({ kind: "archive", item: d })}><Icon name="archive" />{t("documents.archive")}</button>
                      </>
                    )}
                    {wide && <button type="button" className="menu-item" onClick={() => setOpen({ kind: "history", item: d })}><Icon name="history" />{t("documents.versions")}</button>}
                    {wide && <button type="button" className="menu-item text-danger" onClick={() => setOpen({ kind: "remove", item: d })}><Icon name="trash" />{t("documents.remove")}</button>}
                  </RowMenu>
                )}
              </td>
            )}
          </tr>
        )}
      />
      {open?.kind === "upload" && <UploadDialog categories={categories ?? []} onClose={close} onDone={done} />}
      {open?.kind === "version" && <NewVersionDialog document={open.item} onClose={close} onDone={done} />}
      {open?.kind === "history" && <VersionsDialog document={open.item} onClose={close} />}
      {open?.kind === "archive" && (
        <ConfirmDialog title={t("documents.archive")} action={t("documents.archive")} text={t("documents.archiveConfirm", { title: open.item.title })}
          onConfirm={async () => { await documents.archive(open.item.id); notify(t("toast.archived", { name: open.item.title })); await reload(); }} onClose={close} />
      )}
      {open?.kind === "remove" && (
        <ConfirmDialog title={t("documents.remove")} action={t("documents.remove")} text={t("documents.removeConfirm", { title: open.item.title })}
          onConfirm={async () => { await documents.remove(open.item.id); notify(t("toast.removed", { name: open.item.title })); await reload(); }} onClose={close} />
      )}
    </>
  );
}
