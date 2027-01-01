import type { ChatTurn, Me } from "@/types/api";

// With history off, turns live in sessionStorage: they end with the browser tab and at sign-out.
const PREFIX = "turns:";
const MAX_RESENT = 6; // 3 questions and 3 answers
const keyOf = (me: Me) => `${PREFIX}${me.tenant_id}:${me.user_id}`;

export function readTurns(me: Me): ChatTurn[] {
  try { return JSON.parse(sessionStorage.getItem(keyOf(me)) ?? "[]") as ChatTurn[]; } catch { return []; }
}
export function saveTurns(me: Me, turns: ChatTurn[]) { sessionStorage.setItem(keyOf(me), JSON.stringify(turns)); }
export function clearTurns() {
  Object.keys(sessionStorage).filter((k) => k.startsWith(PREFIX)).forEach((k) => sessionStorage.removeItem(k));
}
export const turnsToResend = (turns: ChatTurn[]) => turns.slice(-MAX_RESENT);
