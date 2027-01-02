import type { ProblemKind } from "@/lib/errors";
import type { ChatTurn, Citation, IncidentDraft, Proof, Stage, StreamEvent } from "@/types/api";

/** One question with everything the stream returned for it. */
export interface Exchange {
  question: string;
  stage: Stage | null;
  tools: string[];
  drafts: IncidentDraft[];
  answer: string | null;
  citations: Citation[];
  proof: Proof | null;
  /** failure is set when the request itself failed, and then chooses the design of the error. */
  problem: { kind: "blocked" | "limit" | "error"; message: string; failure?: ProblemKind } | null;
}

export const newExchange = (question: string): Exchange => ({
  question, stage: "checking", tools: [], drafts: [], answer: null, citations: [], proof: null, problem: null,
});

export function applyEvent(exchange: Exchange, event: StreamEvent): Exchange {
  switch (event.type) {
    case "progress": return { ...exchange, stage: event.stage };
    case "tool_call": return { ...exchange, tools: [...exchange.tools, event.tool] };
    case "incident_draft": return { ...exchange, drafts: [...exchange.drafts, event] };
    case "answer": return { ...exchange, answer: event.content, stage: null };
    case "citations": return { ...exchange, citations: event.citations };
    case "proof": return { ...exchange, proof: event };
    case "blocked": case "limit": case "error":
      return { ...exchange, stage: null, problem: { kind: event.type, message: event.message } };
    default: return exchange;
  }
}

export function fromTurns(turns: ChatTurn[]): Exchange[] {
  const exchanges: Exchange[] = [];
  turns.forEach((turn) => {
    if (turn.role === "user") exchanges.push({ ...newExchange(turn.content), stage: null });
    else if (exchanges.length) exchanges[exchanges.length - 1].answer = turn.content;
  });
  return exchanges;
}

/** Only answered questions are sent again, so a blocked one cannot spoil the next. */
export const toTurns = (exchanges: Exchange[]): ChatTurn[] =>
  exchanges.flatMap((e) => e.answer === null ? [] : [{ role: "user" as const, content: e.question }, { role: "assistant" as const, content: e.answer }]);
