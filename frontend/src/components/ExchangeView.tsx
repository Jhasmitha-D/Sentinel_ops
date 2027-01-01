"use client";

import { IncidentDraftCard } from "@/components/IncidentDraftCard";
import { Notice } from "@/components/Notice";
import type { Exchange } from "@/lib/exchange";
import { useI18n } from "@/lib/i18n";

export function ExchangeView({ exchange }: { exchange: Exchange }) {
  const { t, label } = useI18n();
  const { question, stage, tools, drafts, answer, citations, proof, problem } = exchange;
  return (
    <article className="space-y-3">
      <p className="ml-auto w-fit max-w-[85%] rounded-lg bg-blue-800 px-4 py-2 text-sm whitespace-pre-wrap text-white">{question}</p>
      <div className="card space-y-4" aria-live="polite">
        {stage && <p className="text-sm text-slate-600 motion-safe:animate-pulse">{t(`stage.${stage}`)}…</p>}
        {answer !== null && (
          <section>
            <h2 className="sr-only">{t("workspace.answer")}</h2>
            <p data-testid="answer" className="text-sm leading-relaxed whitespace-pre-wrap">{answer}</p>
          </section>
        )}
        {problem && <Notice kind={problem.kind === "limit" ? "warning" : "error"}><strong>{t(`workspace.${problem.kind}`)}.</strong> {problem.message}</Notice>}
        {drafts.map((d) => <IncidentDraftCard key={d.id} draft={d} />)}
        {citations.length > 0 && (
          <section className="text-sm">
            <h3 className="font-medium">{t("workspace.sources")}</h3>
            <ul className="list-disc pl-5">{citations.map((c) => <li key={c.chunk_id}>{t("workspace.source", { title: c.title, version: c.version })}</li>)}</ul>
          </section>
        )}
        {tools.length > 0 && <p className="text-xs text-slate-600">{t("workspace.tools")}: {tools.map((name) => label("tool", name)).join(", ")}</p>}
        {proof && (
          <details className="text-xs text-slate-600">
            <summary className="cursor-pointer">{t("workspace.proof")}</summary>
            <dl className="mt-2 space-y-1">
              <div><dt className="inline font-medium">{t("workspace.proofHash")}:</dt> <dd className="inline font-mono break-all">{proof.proof_hash || t("common.dash")}</dd></div>
              <div><dt className="inline font-medium">{t("workspace.playbook")}:</dt> <dd className="inline">{label("playbook", proof.playbook)}</dd></div>
              <div><dt className="inline font-medium">{t("workspace.model")}:</dt> <dd className="inline">{proof.model || t("common.dash")}</dd></div>
            </dl>
          </details>
        )}
      </div>
    </article>
  );
}
