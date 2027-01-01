"use client";

import { PasswordForm } from "@/components/PasswordForm";
import { auth } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export default function AcceptInvitePage() {
  const { t } = useI18n();
  return <PasswordForm title={t("invite.title")} help={t("invite.help")} label={t("invite.password")} submit={t("invite.submit")} done={t("invite.done")} action={auth.acceptInvite} />;
}
