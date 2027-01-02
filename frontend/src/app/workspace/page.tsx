"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ExchangeView } from "@/components/ExchangeView";
import { HistoryList } from "@/components/HistoryList";
import { Icon } from "@/components/Icon";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { Problem } from "@/components/Problem";
import { ApiError, chat } from "@/lib/api";
import { readTurns, saveTurns, turnsToResend } from "@/lib/browserTurns";
import { errorText, problemKind } from "@/lib/errors";
import { applyEvent, fromTurns, newExchange, toTurns, type Exchange } from "@/lib/exchange";
import { useI18n, type Key } from "@/lib/i18n";
import { isAnalyst, isWideAdmin, useSession } from "@/lib/session";
import { takeQuestion } from "@/lib/status";
import { useAction } from "@/lib/useAction";

const EXAMPLES: Key[] = ["example.leave", "example.laptop"];
const ANALYST_EXAMPLES: Key[] = [...EXAMPLES, "example.cost", "example.phishing"];

export default function WorkspacePage() {
  const { t, language } = useI18n();
  const { me } = useSession();
  const [input, setInput] = useState("");
  // The shell renders this page only in the browser, after the session is loaded.
  const [exchanges, setExchanges] = useState<Exchange[]>(() => me.chat_history ? [] : fromTurns(readTurns(me)));
  const [conversation, setConversation] = useState<string | null>(null);
  const [epoch, setEpoch] = useState(0); // Changes with each conversation, so no card keeps the state of another.
  const [sending, setSending] = useState(false);
  const opening = useAction();
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView?.({ block: "nearest" }); }, [exchanges]);

  const send = async (text: string, earlier = exchanges) => {
    const message = text.trim();
    if (!message || sending) return;
    let current = newExchange(message);
    const show = (next: Exchange) => { current = next; setExchanges([...earlier, next]); };
    show(current);
    setInput("");
    setSending(true);
    try {
      await chat.stream(
        me.chat_history
          ? { message, language, ...(conversation && { conversation_id: conversation }) }
          : { message, language, history: turnsToResend(toTurns(earlier)) },
        (event) => {
          if (event.type === "conversation") setConversation(event.conversation_id);
          else show(applyEvent(current, event));
        },
      );
      if (current.answer === null && !current.problem) show({ ...current, stage: null, problem: { kind: "error", message: t("workspace.noAnswer"), failure: "network" } });
      if (!me.chat_history) saveTurns(me, toTurns([...earlier, current]));
    } catch (e) {
      const kind = e instanceof ApiError && e.status === 429 ? "limit" : "error";
      show({ ...current, stage: null, problem: { kind, message: errorText(e, t), failure: problemKind(e) } });
    } finally {
      setSending(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(input); };
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    void send(input);
  };
  // A question typed on the dashboard is sent as soon as this page is open.
  useEffect(() => {
    const waiting = me.ai_ready ? takeQuestion() : "";
    if (waiting) queueMicrotask(() => void send(waiting));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const example = (text: string) => { setInput(text); box.current?.focus(); };
  const startNew = () => { setExchanges([]); setConversation(null); setEpoch(epoch + 1); if (!me.chat_history) saveTurns(me, []); };
  const open = (id: string) => opening.run(async () => {
    const found = await chat.conversation(id);
    setConversation(id);
    setEpoch((n) => n + 1);
    setExchanges(fromTurns(found.messages));
  });

  return (
    <div className={me.chat_history ? "grid gap-4 lg:grid-cols-[15rem_1fr]" : undefined}>
      {me.chat_history && <HistoryList current={conversation} refreshKey={conversation} onOpen={(id) => { if (!sending) void open(id); }} onDeleted={(id) => { if (id === conversation) startNew(); }} />}
      <div className="flex min-h-[calc(100dvh-5rem)] min-w-0 flex-col gap-3 md:min-h-[calc(100dvh-2rem)]">
        <PageHeader icon="chat" title={t("workspace.title")}>
          {exchanges.length > 0 && <button type="button" className="btn" disabled={sending} onClick={startNew}><Icon name="plus" />{t("workspace.newChat")}</button>}
        </PageHeader>
        {!me.ai_ready && <Notice kind="warning">{t("workspace.notReady")} {isWideAdmin(me) && <Link href="/organisation/settings">{t("workspace.finishSetup")}</Link>}</Notice>}
        <Problem error={opening.error} />
        {exchanges.length === 0 && me.ai_ready && (
          <section className="my-auto w-full space-y-4 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-full bg-dark text-accent"><Icon name="spark" className="size-7" /></span>
            <p className="text-base font-medium">{t("workspace.empty")}</p>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
              {(isAnalyst(me) ? ANALYST_EXAMPLES : EXAMPLES).map((key) => <button key={key} type="button" className="btn justify-start py-2 text-left" onClick={() => example(t(key))}><Icon name="chat" className="size-4 text-main" />{t(key)}</button>)}
            </div>
          </section>
        )}
        <div className="space-y-4">
          {exchanges.map((exchange, i) => (
            <ExchangeView key={`${epoch}-${i}`} exchange={exchange} onRetry={i === exchanges.length - 1 && !sending ? () => void send(exchange.question, exchanges.slice(0, -1)) : undefined} />
          ))}
        </div>
        <div ref={end} className="scroll-mb-28" />
        <form onSubmit={submit} className="sticky bottom-0 mt-auto space-y-1 bg-page pb-2">
          <div className="flex items-end gap-2 rounded-xl border border-edge bg-surface p-2 focus-within:border-main">
            <textarea
              ref={box} aria-label={t("workspace.question")} className="min-h-10 w-full resize-none px-1 text-base outline-none" rows={2} maxLength={4000} value={input} disabled={!me.ai_ready}
              placeholder={t(isAnalyst(me) ? "workspace.placeholderAnalyst" : "workspace.placeholder")} onChange={(e) => setInput(e.target.value)} onKeyDown={onKey}
            />
            <button className="btn btn-primary min-h-10" aria-busy={sending} disabled={!me.ai_ready || sending || !input.trim()}>{!sending && <Icon name="send" />}{t(sending ? "workspace.sending" : "workspace.send")}</button>
          </div>
          {!me.chat_history && <p className="flex items-center gap-1.5 text-xs text-muted"><Icon name="lock" className="size-3.5" />{t("workspace.historyOff")}</p>}
        </form>
      </div>
    </div>
  );
}
