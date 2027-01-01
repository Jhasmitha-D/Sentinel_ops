"use client";

import { useEffect, useState } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { SelectField, TextField } from "@/components/Field";
import { NewVersionDialog } from "@/components/NewVersionDialog";
import { Notice } from "@/components/Notice";
import { PagedTable } from "@/components/PagedTable";
import { UploadDialog } from "@/components/UploadDialog";
import { VersionsDialog } from "@/components/VersionsDialog";
import { documents, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { isAdmin, isWideAdmin, mayManageDocument, useSession } from "@/lib/session";
import { useLoad, usePagedList } from "@/lib/useLoad";
import type { DocumentItem, DocumentStatus } from "@/types/api";

const STATUSES: DocumentStatus[] = ["queued", "held", "processing", "ready", "failed", "archived"];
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
      <div className="flex items-center justify-between gap-4">
        <h1>{t("documents.title")}</h1>
        {isAdmin(me) && <button type="button" className="btn btn-primary" onClick={() => setOpen({ kind: "upload" })}>{t("documents.upload")}</button>}
      </div>
      {uploaded && <Notice kind="success">{t("documents.uploaded")}</Notice>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
        headers={[t("documents.uploadTitle"), t("documents.category"), t("documents.department"), t("documents.level"), t("documents.version"), t("common.status"), t("documents.scan"), t("common.created"), ...(isAdmin(me) ? [t("common.actions")] : [])]}
        row={(d) => (
          <tr key={d.id}>
            <td className="font-medium">{d.title}</td>
            <td>{d.category_name}</td>
            <td>{d.department_name ?? t("documents.wide")}</td>
            <td>{d.access_level}</td>
            <td>{d.version}</td>
            <td>{label("docStatus", d.status)}{d.error && <div className="text-xs text-red-800">{d.error}</div>}</td>
            <td>{label("scan", d.scan_status)}</td>
            <td className="whitespace-nowrap">{date(d.created_at)}</td>
            {isAdmin(me) && (
              <td>
                <div className="flex flex-wrap gap-1">
                  {mayManageDocument(me, d.department_id) && d.status !== "archived" && (
                    <>
                      <button type="button" className="btn" onClick={() => setOpen({ kind: "version", item: d })}>{t("documents.newVersion")}</button>
                      <button type="button" className="btn" onClick={() => setOpen({ kind: "archive", item: d })}>{t("documents.archive")}</button>
                    </>
                  )}
                  {wide && <button type="button" className="btn" onClick={() => setOpen({ kind: "history", item: d })}>{t("documents.versions")}</button>}
                  {wide && <button type="button" className="btn text-red-800" onClick={() => setOpen({ kind: "remove", item: d })}>{t("documents.remove")}</button>}
                </div>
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
          onConfirm={async () => { await documents.archive(open.item.id); await reload(); }} onClose={close} />
      )}
      {open?.kind === "remove" && (
        <ConfirmDialog title={t("documents.remove")} action={t("documents.remove")} text={t("documents.removeConfirm", { title: open.item.title })}
          onConfirm={async () => { await documents.remove(open.item.id); await reload(); }} onClose={close} />
      )}
    </>
  );
}
