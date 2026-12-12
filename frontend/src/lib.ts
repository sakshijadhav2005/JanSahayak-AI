import { useCallback, useEffect, useState } from "react";

/** Tiny hash router: "#/", "#/scheme/ID", "#/saved", "#/ask", "#/check". Works with the back button. */
export function useHashRoute(): string[] {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const onChange = () => {
      setParts(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return parts;
}

export const href = (...parts: string[]) => "#/" + parts.map(encodeURIComponent).join("/");

export function goBack() {
  if (window.history.length > 1) window.history.back();
  else window.location.hash = "#/";
}

/** Saved scheme ids live only on this device. They are public scheme ids, not personal data. */
const SAVED_KEY = "jansahayak.saved";

function readSaved(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(SAVED_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function useSaved() {
  const [saved, setSaved] = useState<string[]>(readSaved);
  useEffect(() => {
    const sync = (e: StorageEvent) => e.key === SAVED_KEY && setSaved(readSaved());
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const toggle = useCallback((id: string) => {
    setSaved((prev) => {
      const next = prev.includes(id) ? prev.filter((x) => x !== id) : [id, ...prev];
      if (!prev.includes(id)) markSeen(id);
      localStorage.setItem(SAVED_KEY, JSON.stringify(next));
      return next;
    });
  }, []);
  return { saved, isSaved: (id: string) => saved.includes(id), toggle };
}


/** When this device last opened each scheme, to badge schemes whose reviewed information
 * changed since. Stays on the device; the server never learns what anyone looked at. */
const SEEN_KEY = "jansahayak.seen";

function readSeen(): Record<string, string> {
  try {
    const v = JSON.parse(localStorage.getItem(SEEN_KEY) ?? "{}");
    return v && typeof v === "object" ? v : {};
  } catch {
    return {};
  }
}

export function markSeen(id: string) {
  const seen = readSeen();
  seen[id] = new Date().toISOString();
  localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
}

export function wasUpdated(id: string, updatedAt: string | null | undefined): boolean {
  const seen = readSeen()[id];
  return Boolean(updatedAt && seen && updatedAt > seen);
}
