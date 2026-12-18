import { useSyncExternalStore } from "react";

// One timestamp per page load, read lazily on the client.
let clientNow: number | null = null;

const subscribe = () => () => {};
const getSnapshot = () => (clientNow ??= Date.now());
const getServerSnapshot = () => null;

/**
 * The current time for time-relative UI ("New" badges), or null while
 * server-rendering and hydrating. Calling Date.now() during render would give
 * the server and the browser different answers (a hydration mismatch) and is
 * impure; this reads it once, outside render, and keeps it for the page.
 */
export function useNow(): number | null {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

/** Whether `iso` falls within `days` before `now`. False while `now` is unknown. */
export function isWithinDays(iso: string | null | undefined, days: number, now: number | null): boolean {
  if (!iso || now === null) return false;
  const t = new Date(iso).getTime();
  return Number.isFinite(t) && now - t < days * 24 * 60 * 60 * 1000;
}
