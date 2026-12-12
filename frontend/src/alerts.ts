import { useCallback, useEffect, useState } from "react";
import type { Lang } from "./api";

/** Opt-in alerts when a followed scheme's reviewed information changes (Web Push).
 *  The browser gives the server an anonymous push address; we never ask for a name or number.
 *  The followed scheme ids are public ids, kept on this device so the button knows its state. */
const KEY = "jansahayak.alerts";

type Options = { enabled: boolean; public_key: string | null };
let optionsPromise: Promise<Options> | null = null;

export const alertsSupported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window
  && window.isSecureContext;

function options(): Promise<Options> {
  optionsPromise ??= fetch("/api/v1/alerts/options").then((r) => (r.ok ? r.json() : { enabled: false, public_key: null }))
    .catch(() => ({ enabled: false, public_key: null }));
  return optionsPromise;
}

function readFollowed(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function keyBytes(b64u: string): Uint8Array {
  const raw = atob(b64u.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (b64u.length % 4)) % 4));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function subscription(publicKey: string, create: boolean): Promise<PushSubscription | null> {
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const existing = await reg.pushManager.getSubscription();
  if (existing || !create) return existing;
  return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) });
}

async function save(sub: PushSubscription, schemeIds: string[], language: Lang): Promise<void> {
  const json = sub.toJSON();
  const res = await fetch("/api/v1/alerts/subscription", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ endpoint: json.endpoint, keys: json.keys, scheme_ids: schemeIds, language }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? "failed");
}

export type AlertState = "unavailable" | "off" | "on" | "blocked" | "busy";

/** One scheme's alert button: whether it's available, followed, and how to toggle it. */
export function useSchemeAlert(schemeId: string, language: Lang) {
  const [available, setAvailable] = useState(false);
  const [followed, setFollowed] = useState(() => readFollowed().includes(schemeId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!alertsSupported()) return;
    let live = true;
    options().then((o) => live && setAvailable(o.enabled && !!o.public_key));
    return () => { live = false; };
  }, []);
  useEffect(() => setFollowed(readFollowed().includes(schemeId)), [schemeId]);

  const toggle = useCallback(async () => {
    const o = await options();
    if (!o.public_key) return;
    setBusy(true);
    setError("");
    try {
      const current = readFollowed();
      if (!followed) {
        if ((await Notification.requestPermission()) !== "granted") throw new Error("blocked");
        // The browser itself can refuse (no push service, push turned off, private window).
        const sub = await subscription(o.public_key, true).catch(() => null);
        if (!sub) throw new Error("browser");
        const next = [...new Set([...current, schemeId])];
        await save(sub, next, language);
        localStorage.setItem(KEY, JSON.stringify(next));
        setFollowed(true);
      } else {
        const next = current.filter((id) => id !== schemeId);
        const sub = await subscription(o.public_key, false);
        if (sub) {
          await save(sub, next, language);  // an empty list deletes the server's copy
          if (!next.length) await sub.unsubscribe();
        }
        localStorage.setItem(KEY, JSON.stringify(next));
        setFollowed(false);
      }
    } catch (e) {
      const reason = e instanceof Error ? e.message : "";
      setError(reason === "blocked" || reason === "browser" ? reason : "failed");
    } finally {
      setBusy(false);
    }
  }, [followed, schemeId, language]);

  const blocked = available && typeof Notification !== "undefined" && Notification.permission === "denied";
  const state: AlertState = !available ? "unavailable" : busy ? "busy" : blocked || error === "blocked" ? "blocked" : followed ? "on" : "off";
  return { state, failed: error === "failed", unsupported: error === "browser", toggle };
}
