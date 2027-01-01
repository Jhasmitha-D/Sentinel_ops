"use client";

import { PasswordForm } from "@/components/PasswordForm";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function ResetPasswordPage() {
  const { t } = useI18n();
  return <PasswordForm title={t("reset.title")} help={t("reset.help")} label={t("password.new")} submit={t("common.save")} done={t("reset.done")} action={auth.reset} />;
}
