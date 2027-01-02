"use client";

import { Children, cloneElement, type ReactElement, type ReactNode } from "react";
import { Empty } from "@/components/Empty";
import type { IconName } from "@/components/Icon";
import { Loading } from "@/components/Loading";
import { Problem } from "@/components/Problem";
import { useI18n } from "@/lib/i18n";
import type { usePagedList } from "@/lib/useLoad";

type Row = ReactElement<{ children: ReactNode }>;
interface Props<T> {
  list: Omit<ReturnType<typeof usePagedList<T>>, "reload"> & { reload?: () => Promise<void> };
  headers: string[];
  row: (item: T) => Row;
  icon?: IconName;
}

/** Gives each cell its column name, which a phone shows beside the value. */
const label = (row: Row, headers: string[]) => cloneElement(row, {
  children: Children.toArray(row.props.children).map((cell, i) => cloneElement(cell as ReactElement<{ "data-label"?: string }>, { "data-label": headers[i] })),
});

export function PagedTable<T>({ list, headers, row, icon }: Props<T>) {
  const { t } = useI18n();
  if (list.error) return <Problem error={list.error} onRetry={list.reload && (() => void list.reload?.())} />;
  if (!list.items) return <Loading />;
  return (
    <div className="space-y-2">
      {list.items.length === 0 ? <Empty icon={icon} /> : (
        <div className="@container overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="table">
            <thead><tr>{headers.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
            <tbody>{list.items.map((item) => label(row(item), headers))}</tbody>
          </table>
        </div>
      )}
      {(list.page > 0 || list.hasNext) && (
        <div className="flex items-center gap-2">
          <button type="button" className="btn" disabled={list.page === 0} onClick={() => list.setPage(list.page - 1)}>{t("common.previous")}</button>
          {t("common.page", { page: list.page + 1 })}
          <button type="button" className="btn" disabled={!list.hasNext} onClick={() => list.setPage(list.page + 1)}>{t("common.next")}</button>
        </div>
      )}
    </div>
  );
}
