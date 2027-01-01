"use client";

import { createContext, useContext, type ReactNode } from "react";
import type { Me } from "@/types/api";

export interface Session { me: Me; setMe: (me: Me) => void }
const Context = createContext<Session | null>(null);

export function SessionProvider({ value, children }: { value: Session; children: ReactNode }) {
  return <Context value={value}>{children}</Context>;
}
export function useSession() {
  const value = useContext(Context);
  if (!value) throw new Error("useSession needs SessionProvider");
  return value;
}

// These rules only decide what to show. The server enforces every one of them.
export const isAnalyst = (me: Me) => me.role !== "viewer";
export const isAdmin = (me: Me) => me.role === "admin";
export const isWideAdmin = (me: Me) => me.role === "admin" && me.all_departments;
export const mayManageDocument = (me: Me, departmentId: string | null) =>
  isAdmin(me) && (isWideAdmin(me) || me.departments.some((d) => d.id === departmentId));
