import { useSyncExternalStore } from "react";

/** What the app is doing now, for the parts of the frame that always show it. */
export interface Status { pending: number; reachable: boolean; toasts: { id: number; text: string }[] }

const START: Status = { pending: 0, reachable: true, toasts: [] };
const TOAST_MS = 5000;
let status = START;
let nextId = 0;
const listeners = new Set<() => void>();

function update(change: Partial<Status>) {
  status = { ...status, ...change };
  listeners.forEach((listener) => listener());
}
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
};
export const useStatus = () => useSyncExternalStore(subscribe, () => status, () => START);

/** Counts a request while it runs and notes whether the server answered at all. */
export async function track(request: () => Promise<Response>) {
  update({ pending: status.pending + 1 });
  try {
    const response = await request();
    if (!status.reachable) update({ reachable: true });
    return response;
  } catch (e) {
    update({ reachable: false });
    throw e;
  } finally {
    update({ pending: status.pending - 1 });
  }
}
export const setReachable = (reachable: boolean) => update({ reachable });

/** Confirms a finished change for a few seconds. */
export function notify(text: string) {
  const id = ++nextId;
  update({ toasts: [...status.toasts, { id, text }] });
  setTimeout(() => dismiss(id), TOAST_MS);
}
export const dismiss = (id: number) => update({ toasts: status.toasts.filter((toast) => toast.id !== id) });

const online = (listener: () => void) => {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => { window.removeEventListener("online", listener); window.removeEventListener("offline", listener); };
};
export const useOnline = () => useSyncExternalStore(online, () => navigator.onLine, () => true);

// A question typed on the dashboard, kept out of the address because addresses are logged.
let question = "";
export const passQuestion = (text: string) => { question = text; };
export const takeQuestion = () => { const text = question; question = ""; return text; };

// Tells a session that ended apart from a first visit, so the sign-in page can explain it.
let signedIn = false;
export const markSignedIn = (value: boolean) => { signedIn = value; };
export const wasSignedIn = () => signedIn;
