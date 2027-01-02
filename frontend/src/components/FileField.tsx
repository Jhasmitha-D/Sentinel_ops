"use client";

import { TextField } from "@/components/Field";
import { useI18n, type Key } from "@/lib/i18n";

const MAX_BYTES = 5 * 1024 * 1024;
const ALLOWED = [".pdf", ".docx", ".txt", ".md"];

/** Returns the message to show, or null if the file can be sent. The server checks again. */
export function fileProblem(file: File): Key | null {
  if (!ALLOWED.some((end) => file.name.toLowerCase().endsWith(end))) return "documents.badType";
  return file.size > MAX_BYTES ? "error.413" : null;
}

export function FileField({ onPick }: { onPick: (file: File | null) => void }) {
  const { t } = useI18n();
  return <TextField label={t("documents.file")} help={t("documents.fileHelp")} type="file" accept={ALLOWED.join(",")} required onChange={(e) => onPick(e.target.files?.[0] ?? null)} />;
}
