import { ApiError } from "@/lib/api";
import type { Key } from "@/lib/i18n";

/** Each kind has its own icon, colours and title in Problem.tsx. */
export type ProblemKind = "network" | "session" | "forbidden" | "missing" | "conflict" | "file" | "input" | "limit" | "blocked" | "server";

/** An error found before anything was sent, with its words already translated. */
export class Told extends Error {
  constructor(public kind: ProblemKind, message: string) { super(message); }
}

const KINDS: Record<number, ProblemKind> = { 400: "input", 401: "session", 403: "forbidden", 404: "missing", 409: "conflict", 413: "file", 422: "input", 429: "limit" };
const TRANSLATED = [400, 401, 403, 404, 409, 413, 429];
// For these the server's own text says what to change, so it is added.
const WITH_DETAIL = [400, 409, 429];

export function problemKind(error: unknown): ProblemKind {
  if (error instanceof Told) return error.kind;
  if (typeof error === "string") return "input";
  if (error instanceof SyntaxError) return "server"; // The answer was not readable.
  return error instanceof ApiError ? KINDS[error.status] ?? "server" : "network";
}

export function errorText(error: unknown, t: (key: Key) => string): string {
  if (error instanceof Told) return error.message;
  if (typeof error === "string") return error;
  if (error instanceof SyntaxError) return t("error.other");
  if (!(error instanceof ApiError)) return t("error.network");
  if (!TRANSLATED.includes(error.status)) return t(error.status === 422 ? "error.400" : "error.other");
  const text = t(`error.${error.status}` as Key);
  return WITH_DETAIL.includes(error.status) && error.message ? `${text} ${error.message}` : text;
}
