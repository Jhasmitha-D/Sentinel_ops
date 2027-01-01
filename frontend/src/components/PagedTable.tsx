"use client";

import type { ReactNode } from "react";
import { Notice } from "@/components/Notice";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";
import type { usePagedList } from "@/lib/useLoad";

interface Props<T> {
  list: Omit<ReturnType<typeof usePagedList<T>>, "reload">;
  headers: string[];
  row: (item: T) => ReactNode;
}

export function PagedTable<T>({ list, headers, row }: Props<T>) {
  const { t } = useI18n();
  if (list.error) return <Notice kind="error">{errorText(list.error, t)}</Notice>;
  if (!list.items) return <p className="text-sm text-slate-600">{t("common.loading")}</p>;
  return (
    <div className="space-y-3">
      {list.items.length === 0 ? <p className="text-sm text-slate-600">{t("common.empty")}</p> : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="table">
            <thead><tr>{headers.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
            <tbody>{list.items.map(row)}</tbody>
          </table>
        </div>
      )}
      {(list.page > 0 || list.hasNext) && (
        <div className="flex items-center gap-3 text-sm">
          <button type="button" className="btn" disabled={list.page === 0} onClick={() => list.setPage(list.page - 1)}>{t("common.previous")}</button>
          {t("common.page", { page: list.page + 1 })}
          <button type="button" className="btn" disabled={!list.hasNext} onClick={() => list.setPage(list.page + 1)}>{t("common.next")}</button>
        </div>
      )}
    </div>
  );
}
