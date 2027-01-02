"use client";

import type { ReactNode } from "react";
import { Problem } from "@/components/Problem";
import { ApiError } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Me } from "@/types/api";

/** Hides a page the role cannot use. The server refuses the data in any case. */
export function Guard({ allow, children }: { allow: (me: Me) => boolean; children: ReactNode }) {
  return allow(useSession().me) ? children : <Problem error={new ApiError(403, "")} />;
}
