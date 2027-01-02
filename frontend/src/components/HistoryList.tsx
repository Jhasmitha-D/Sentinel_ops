"use client";

import { useState } from "react";
import { Icon } from "@/components/Icon";
import { Loading } from "@/components/Loading";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Problem } from "@/components/Problem";
import { chat } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { usePagedList } from "@/lib/useLoad";
import type { Conversation } from "@/types/api";

interface Props { current: string | null; refreshKey: string | null; onOpen: (id: string) => void; onDeleted: (id: string) => void }

export function HistoryList({ current, refreshKey, onOpen, onDeleted }: Props) {
  const { t, date } = useI18n();
  const list = usePagedList((page) => chat.conversations(page), [refreshKey]);
  const [removing, setRemoving] = useState<Conversation | null>(null);
  return (
    <aside aria-label={t("history.title")} className="space-y-2">
      <h2 className="flex items-center gap-2"><Icon name="history" />{t("history.title")}</h2>
      <Problem error={list.error} onRetry={() => void list.reload()} />
      {!list.items && !list.error && <Loading />}
      {list.items?.length === 0 && <p className="text-muted">{t("common.empty")}</p>}
      <ul className="max-h-48 space-y-1 overflow-y-auto lg:max-h-none">
        {list.items?.map((c) => (
          <li key={c.id} className="flex items-start gap-1">
            <button type="button" aria-current={c.id === current || undefined} onClick={() => onOpen(c.id)} className="min-w-0 flex-1 cursor-pointer rounded-md px-2 py-1 text-left text-sm hover:bg-soft aria-[current=true]:bg-soft">
              <span className="block truncate">{c.title}</span><span className="text-xs text-muted">{date(c.created_at)}</span>
            </button>
            <button type="button" aria-label={t("history.delete", { title: c.title })} className="cursor-pointer rounded-md px-2 py-1 text-sm text-danger hover:bg-danger-soft" onClick={() => setRemoving(c)}><Icon name="trash" /></button>
          </li>
        ))}
      </ul>
      {(list.page > 0 || list.hasNext) && (
        <div className="flex gap-2">
          <button type="button" className="btn" disabled={list.page === 0} onClick={() => list.setPage(list.page - 1)}>{t("common.previous")}</button>
          <button type="button" className="btn" disabled={!list.hasNext} onClick={() => list.setPage(list.page + 1)}>{t("common.next")}</button>
        </div>
      )}
      {removing && (
        <ConfirmDialog title={removing.title} text={t("history.confirm")} action={t("common.delete")}
          onConfirm={async () => { await chat.remove(removing.id); onDeleted(removing.id); await list.reload(); }} onClose={() => setRemoving(null)} />
      )}
    </aside>
  );
}
