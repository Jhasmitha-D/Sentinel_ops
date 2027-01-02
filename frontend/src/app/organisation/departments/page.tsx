"use client";

import { Loading } from "@/components/Loading";
import { IconButton } from "@/components/IconButton";
import { Icon } from "@/components/Icon";
import { Empty } from "@/components/Empty";
import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { TextField } from "@/components/Field";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { auth, organisation } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { notify } from "@/lib/status";
import { useAction } from "@/lib/useAction";
import { useLoad } from "@/lib/useLoad";
import type { IdName } from "@/types/api";

export default function DepartmentsPage() {
  const { t } = useI18n();
  const { busy, error, run } = useAction();
  const { setMe } = useSession();
  const list = useLoad(() => organisation.departments(), []);
  // The other pages offer the departments of the session, so it is loaded again too.
  const refresh = async () => { await list.reload(); setMe(await auth.me()); };
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<IdName | null>(null);
  const [removing, setRemoving] = useState<IdName | null>(null);
  const add = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => { await organisation.addDepartment(name.trim()); notify(t("toast.added", { name: name.trim() })); setName(""); await refresh(); });
  };
  const rename = () => run(async () => {
    await organisation.renameDepartment(editing!.id, editing!.name.trim());
    notify(t("toast.updated", { name: editing!.name.trim() }));
    setEditing(null);
    await refresh();
  });
  return (
    <>
      <PageHeader icon="building" title={t("org.departments")} help={t("departments.help")} />
      <form onSubmit={add} className="card flex items-end gap-2 p-3">
        <div className="flex-1"><TextField label={t("departments.new")} required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} /></div>
        <button className="btn btn-primary" aria-busy={busy} disabled={busy}>{!busy && <Icon name="plus" />}{t("common.add")}</button>
      </form>
      <Problem error={error || list.error} />
      {!list.data && !list.error && <Loading />}
      {list.data?.length === 0 && <Empty icon="building" />}
      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {list.data?.map((d) => (
          <li key={d.id} className="card flex items-center gap-2 p-2.5">
            {editing?.id === d.id ? (
              <form className="flex flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void rename(); }}>
                <input aria-label={t("common.name")} className="input" required maxLength={100} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                <button className="btn" disabled={busy}>{t("common.save")}</button>
                <button type="button" className="btn" onClick={() => setEditing(null)}>{t("common.cancel")}</button>
              </form>
            ) : (
              <>
                <Icon name="building" className="size-4 text-main" /><span className="min-w-0 flex-1 font-medium wrap-anywhere">{d.name}</span>
                <IconButton icon="pencil" label={`${t("common.edit")}: ${d.name}`} onClick={() => setEditing(d)} />
                <IconButton icon="trash" danger label={`${t("common.delete")}: ${d.name}`} onClick={() => setRemoving(d)} />
              </>
            )}
          </li>
        ))}
      </ul>
      {removing && (
        <ConfirmDialog title={t("common.delete")} text={t("departments.deleteConfirm", { name: removing.name })} action={t("common.delete")} onClose={() => setRemoving(null)}
          onConfirm={async () => { await organisation.removeDepartment(removing.id); notify(t("toast.removed", { name: removing.name })); await refresh(); }} />
      )}
    </>
  );
}
