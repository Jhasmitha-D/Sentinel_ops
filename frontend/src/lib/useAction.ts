import { useCallback, useState } from "react";
import { errorText } from "@/lib/errors";
import { useI18n } from "@/lib/i18n";

/** Runs one request at a time and keeps its busy state and translated error. Returns true on success. */
export function useAction() {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await action();
      return true;
    } catch (e) {
      setError(errorText(e, t));
      return false;
    } finally {
      setBusy(false);
    }
  }, [t]);
  return { busy, error, setError, run };
}
