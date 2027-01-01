"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { ExchangeView } from "@/components/ExchangeView";
import { HistoryList } from "@/components/HistoryList";
import { Notice } from "@/components/Notice";
import { ApiError, chat } from "@/lib/api";
import { readTurns, saveTurns, turnsToResend } from "@/lib/browserTurns";
import { errorText } from "@/lib/errors";
import { applyEvent, fromTurns, newExchange, toTurns, type Exchange } from "@/lib/exchange";
import { useI18n } from "@/lib/i18n";
import { isAnalyst, isWideAdmin, useSession } from "@/lib/session";
import { useAction } from "@/lib/useAction";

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
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView?.({ block: "nearest" }); }, [exchanges]);

  const send = async () => {
    const message = input.trim();
    if (!message || sending) return;
    const earlier = exchanges;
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
      if (current.answer === null && !current.problem) show({ ...current, stage: null, problem: { kind: "error", message: t("workspace.noAnswer") } });
      if (!me.chat_history) saveTurns(me, toTurns([...earlier, current]));
    } catch (e) {
      const kind = e instanceof ApiError && e.status === 429 ? "limit" : "error";
      show({ ...current, stage: null, problem: { kind, message: errorText(e, t) } });
    } finally {
      setSending(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(); };
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    void send();
  };
  const startNew = () => { setExchanges([]); setConversation(null); setEpoch(epoch + 1); if (!me.chat_history) saveTurns(me, []); };
  const open = (id: string) => opening.run(async () => {
    const found = await chat.conversation(id);
    setConversation(id);
    setEpoch((n) => n + 1);
    setExchanges(fromTurns(found.messages));
  });

  return (
    <div className={me.chat_history ? "grid gap-6 lg:grid-cols-[16rem_1fr]" : undefined}>
      {me.chat_history && <HistoryList current={conversation} refreshKey={conversation} onOpen={(id) => { if (!sending) void open(id); }} onDeleted={(id) => { if (id === conversation) startNew(); }} />}
      <div className="mx-auto w-full max-w-3xl space-y-5">
        <div className="flex items-center justify-between gap-4">
          <h1>{t("workspace.title")}</h1>
          {exchanges.length > 0 && <button type="button" className="btn" disabled={sending} onClick={startNew}>{t("workspace.newChat")}</button>}
        </div>
        {!me.ai_ready && <Notice kind="warning">{t("workspace.notReady")} {isWideAdmin(me) && <Link href="/organisation/settings">{t("workspace.finishSetup")}</Link>}</Notice>}
        <Notice kind="error">{opening.error}</Notice>
        {exchanges.length === 0 && me.ai_ready && <p className="text-sm text-slate-600">{t("workspace.empty")}</p>}
        {exchanges.map((exchange, i) => <ExchangeView key={`${epoch}-${i}`} exchange={exchange} />)}
        <div ref={end} />
        <form onSubmit={submit} className="space-y-2">
          <div className="flex items-end gap-2">
            <textarea
              aria-label={t("workspace.question")} className="input" rows={2} maxLength={4000} value={input} disabled={!me.ai_ready}
              placeholder={t(isAnalyst(me) ? "workspace.placeholderAnalyst" : "workspace.placeholder")} onChange={(e) => setInput(e.target.value)} onKeyDown={onKey}
            />
            <button className="btn btn-primary" disabled={!me.ai_ready || sending || !input.trim()}>{t(sending ? "workspace.sending" : "workspace.send")}</button>
          </div>
          {!me.chat_history && <p className="text-xs text-slate-600">{t("workspace.historyOff")}</p>}
        </form>
      </div>
    </div>
  );
}
