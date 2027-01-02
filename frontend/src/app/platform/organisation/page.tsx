"use client";

import { PageHeader } from "@/components/PageHeader";
import { IconButton } from "@/components/IconButton";
import { Icon } from "@/components/Icon";
import { Badge } from "@/components/Badge";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { AccessDialog } from "@/components/AccessDialog";
import { Problem } from "@/components/Problem";
import { PagedTable } from "@/components/PagedTable";
import { ApiError, platform } from "@/lib/api";
import { problemKind } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import { useLoad, usePagedList } from "@/lib/useLoad";
import type { OrgUser } from "@/types/api";

export default function PlatformOrganisationPage() {
  const { t } = useI18n();
  const params = useSearchParams();
  const id = params.get("id") ?? "";
  const [showContent, setShowContent] = useState(false);
  return (
    <>
      <PageHeader icon="building" title={params.get("name")} />
      <UserAccess id={id} />
      <section className="space-y-3">
        <h2>{t("platform.content")}</h2>
        <p className="text-sm text-muted">{t("platform.contentHelp")}</p>
        {/* Every read is logged, so nothing is loaded until it is asked for. */}
        {showContent ? <Content id={id} /> : <button type="button" className="btn" onClick={() => setShowContent(true)}><Icon name="search" />{t("platform.showContent")}</button>}
      </section>
    </>
  );
}

function UserAccess({ id }: { id: string }) {
  const { t } = useI18n();
  const { data, error, reload } = useLoad(() => platform.users(id), [id]);
  const [editing, setEditing] = useState<OrgUser | null>(null);
  const names = (u: OrgUser) => u.all_departments ? t("account.allDepartments") : data?.departments.filter((d) => u.department_ids.includes(d.id)).map((d) => d.name).join(", ") || t("common.dash");
  return (
    <section className="space-y-3">
      <h2>{t("platform.grants")}</h2>
      <PagedTable
        list={{ items: data?.users ?? null, error, page: 0, hasNext: false, setPage: () => {}, reload }}
        headers={[t("login.email"), t("users.role"), t("users.access"), t("common.status"), t("common.actions")]}
        row={(u) => (
          <tr key={u.id}>
            <td>{u.email}</td><td>{t(`role.${u.role}`)}</td><td>{names(u)}</td><td><Badge code={u.status}>{t(`userStatus.${u.status}`)}</Badge></td>
            <td><IconButton icon="pencil" label={t("users.changeAccess")} onClick={() => setEditing(u)} /></td>
          </tr>
        )}
      />
      {editing && (
        <AccessDialog user={editing} departments={data?.departments ?? []} withRole={false} onClose={() => setEditing(null)}
          onSave={async ({ all_departments, department_ids, primary_department_id }) => { await platform.setGrants(id, editing.id, { all_departments, department_ids, primary_department_id }); await reload(); }} />
      )}
    </section>
  );
}

function Content({ id }: { id: string }) {
  const { t, label, date } = useI18n();
  const docs = usePagedList((page) => platform.documents(id, page), [id]);
  const chats = usePagedList((page) => platform.conversations(id, page), [id]);
  const error = docs.error ?? chats.error;
  if (error) return <Problem error={error instanceof ApiError && error.status === 403 ? t("platform.contentDenied") : error} kind={problemKind(error)} />;
  return (
    <div className="space-y-4">
      <h3 className="text-sm font-medium">{t("documents.title")}</h3>
      <PagedTable list={docs} headers={[t("documents.uploadTitle"), t("documents.department"), t("documents.level"), t("documents.version"), t("common.status")]} row={(d) => (
        <tr key={d.id}><td>{d.title}</td><td>{d.department_name ?? t("documents.wide")}</td><td>{d.access_level}</td><td>{d.version}</td><td><Badge code={d.status}>{label("docStatus", d.status)}</Badge></td></tr>
      )} />
      <h3 className="text-sm font-medium">{t("platform.conversations")}</h3>
      <PagedTable list={chats} headers={[t("usage.user"), t("common.created"), t("platform.conversations")]} row={(c) => (
        <tr key={c.id}>
          <td>{c.user_email}</td><td>{date(c.created_at)}</td>
          <td><details><summary className="cursor-pointer">{c.title}</summary>{c.messages.map((m, i) => <p key={i} className={`mt-2 whitespace-pre-wrap ${m.role === "user" ? "font-medium" : ""}`}>{m.content}</p>)}</details></td>
        </tr>
      )} />
    </div>
  );
}
