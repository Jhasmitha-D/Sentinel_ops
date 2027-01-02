"use client";

import { Icon } from "@/components/Icon";
import { IncidentDraftCard } from "@/components/IncidentDraftCard";
import { Problem } from "@/components/Problem";
import { StageProgress } from "@/components/StageProgress";
import type { Exchange } from "@/lib/exchange";
import { useI18n } from "@/lib/i18n";

/** onRetry sends the same question again. It is offered only when nothing was wrong with the question. */
export function ExchangeView({ exchange, onRetry }: { exchange: Exchange; onRetry?: () => void }) {
  const { t, label } = useI18n();
  const { question, stage, tools, drafts, answer, citations, proof, problem } = exchange;
  const details = proof || tools.length > 0;
  return (
    <article className="space-y-2">
      <p className="ml-auto w-fit max-w-[85%] rounded-xl rounded-br-sm bg-main px-3 py-2 wrap-anywhere whitespace-pre-wrap text-surface">{question}</p>
      <div className="flex items-start gap-2">
        <span className="mt-1 hidden size-8 shrink-0 place-items-center rounded-full bg-dark text-accent sm:grid"><Icon name="spark" /></span>
        <div className="card min-w-0 flex-1 space-y-3 p-3" aria-live="polite">
          {stage && <StageProgress stage={stage} />}
          {answer !== null && (
            <section>
              <h2 className="sr-only">{t("workspace.answer")}</h2>
              <p data-testid="answer" className="text-base leading-relaxed wrap-anywhere whitespace-pre-wrap">{answer}</p>
            </section>
          )}
          {problem && <Problem error={problem.message || " "} kind={problem.failure ?? (problem.kind === "error" ? "server" : problem.kind)} title={`${t(`workspace.${problem.kind}`)}.`} onRetry={problem.kind === "blocked" ? undefined : onRetry} />}
          {drafts.map((d) => <IncidentDraftCard key={d.id} draft={d} />)}
          {citations.length > 0 && (
            <section>
              <h3 className="sr-only">{t("workspace.sources")}</h3>
              <ul aria-label={t("workspace.sources")} className="flex flex-wrap gap-1.5">{citations.map((c) => <li key={c.chunk_id} className="flex items-center gap-1.5 rounded-full border border-light bg-soft px-2.5 py-1 text-xs"><Icon name="document" className="size-3.5 text-main" /><span>{t("workspace.source", { title: c.title, version: c.version })}</span></li>)}</ul>
            </section>
          )}
          {details && (
            <details className="text-xs text-muted">
              <summary className="w-fit cursor-pointer">{t("workspace.proof")}</summary>
              {tools.length > 0 && <p className="mt-2">{t("workspace.tools")}: {tools.map((name) => label("tool", name)).join(", ")}</p>}
              {proof && (
                <dl className="mt-1 space-y-1">
                  <div><dt className="inline font-medium">{t("workspace.proofHash")}:</dt> <dd className="inline font-mono break-all">{proof.proof_hash || t("common.dash")}</dd></div>
                  <div><dt className="inline font-medium">{t("workspace.playbook")}:</dt> <dd className="inline">{label("playbook", proof.playbook)}</dd></div>
                  <div><dt className="inline font-medium">{t("workspace.model")}:</dt> <dd className="inline">{proof.model || t("common.dash")}</dd></div>
                </dl>
              )}
            </details>
          )}
        </div>
      </div>
    </article>
  );
}
