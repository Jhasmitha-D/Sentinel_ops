import { ApiError } from "@/lib/api";
import type { Key } from "@/lib/i18n";

const TRANSLATED = [400, 401, 403, 404, 409, 413, 429];
// For these the server's own text says what to change, so it is added.
const WITH_DETAIL = [400, 409, 429];

export function errorText(error: unknown, t: (key: Key) => string): string {
  if (!(error instanceof ApiError)) return t("error.network");
  if (!TRANSLATED.includes(error.status)) return t("error.other");
  const text = t(`error.${error.status}` as Key);
  return WITH_DETAIL.includes(error.status) && error.message ? `${text} ${error.message}` : text;
}
